from sqlalchemy import create_engine, Index, Table, MetaData
from sqlalchemy.orm import sessionmaker
import logging
import os
import json
from tenacity import retry, stop_after_attempt, wait_fixed
from sqlalchemy.exc import OperationalError
from sqlalchemy.sql import text
from functools import lru_cache
from sqlalchemy.sql import text
from typing import Dict, List, Optional
import time
from datetime import datetime

from models import Base, User, Word, LearnedWord

# Configure basic logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Get environment configuration
ENV = os.getenv("ENV", "PROD")

# Configure database URL based on environment
DATABASE_URL = os.getenv('DATABASE_URL_PROD')

if not DATABASE_URL:
    raise ValueError("No DATABASE_URL_PROD provided. Set DATABASE_URL_PROD environment variable")

# Use connection pooling for better performance
engine = create_engine(
    DATABASE_URL, 
    pool_size=20,  # Increased pool size
    max_overflow=30,  # Increased max overflow
    pool_pre_ping=True,
    pool_recycle=3600,  # Recycle connections after 1 hour
    pool_timeout=30  # Timeout for getting a connection
)

# Create session factory with better configuration
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False  # Prevent unnecessary SQL queries
)

# Add context manager for sessions
class DatabaseSession:
    def __init__(self):
        self.session = SessionLocal()
    
    def __enter__(self):
        return self.session
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None:
            self.session.rollback()
        self.session.close()

# Replace all session creation with this context manager
def get_db():
    return DatabaseSession()

# Add indexes to improve query performance
Index("idx_words_level", Word.level)
Index("idx_words_word_level", Word.word, Word.level)
Index("idx_learned_words_user_word", LearnedWord.user_id, LearnedWord.word_id)
Index("idx_users_telegram_id", User.telegram_id)

def log_operational_error(e: OperationalError):
    """Log detailed information about an OperationalError."""
    logger.error(
        f"OperationalError: pgcode={e.orig.pgcode if e.orig else 'None'}, "
        f"pgerror={e.orig.pgerror if e.orig else 'None'}, "
        f"details={str(e)}"
    )

def log_connection_error(e: OperationalError):
    """Log detailed information about a connection error."""
    logger.error(
        f"ConnectionError: pgcode={e.orig.pgcode if e.orig else 'None'}, "
        f"pgerror={e.orig.pgerror if e.orig else 'None'}, "
        f"details={str(e)}"
    )

def init_db():
    """Initialize the database."""
    try:
        # Create all tables
        Base.metadata.create_all(engine)
        logger.info("Database tables created successfully")
        
        # Import words from JSON if the words table is empty
        session = SessionLocal()
        if session.query(Word).count() == 0:
            import_words_from_json()
            logger.info("Words imported successfully")
        session.close()
    except OperationalError as e:
        log_operational_error(e)
        raise
    except Exception as e:
        logger.error(f"Database initialization error: {str(e)}")
        raise

def import_words_from_json():
    """Import words from JSON file into database."""
    try:
        with open('words.json', 'r', encoding='utf-8') as file:
            words_data = json.load(file)
        session = SessionLocal()
        for level, words in words_data.items():
            for word_data in words:
                word = Word(
                    word=word_data['word'],
                    transcription=word_data.get('transcription', ''),
                    translation=word_data.get('translation', ''),
                    example=word_data.get('example', ''),
                    example_translation=word_data.get('example_translation', ''),
                    level=level
                )
                session.add(word)
        
        session.commit()
        logger.info("Words imported from JSON successfully")
    except OperationalError as e:
        log_operational_error(e)
        session.rollback()
        raise
    except Exception as e:
        logger.error(f"Error importing words from JSON: {e}")
        session.rollback()
        raise
    finally:
        session.close()

def get_or_create_user(telegram_id: int, username: str = None, first_name: str = None) -> User:
    """Get existing user or create a new one."""
    session = SessionLocal()
    try:
        logger.info(f"Attempting to get/create user with telegram_id: {telegram_id}")
        user = session.query(User).filter(User.telegram_id == telegram_id).first()
        if not user:
            logger.info(f"Creating new user with telegram_id: {telegram_id}")
            user = User(telegram_id=telegram_id, username=username, first_name=first_name)
            session.add(user)
            session.commit()
            logger.info(f"New user created with id: {user.id}")
        else:
            # Update first_name if it has changed
            if user.first_name != first_name:
                user.first_name = first_name
                session.commit()
                logger.info(f"Updated first_name for user {user.id}")
        return user
    except OperationalError as e:
        log_connection_error(e)
        session.rollback()
        raise
    except Exception as e:
        logger.error(f"Error in get_or_create_user: {e}")
        session.rollback()
        raise
    finally:
        session.close()

def mark_word_as_learned(telegram_id: int, word: str, level: str) -> bool:
    """Mark a word as learned for a user."""
    start_time = time.time()
    logger.info(f"[PERF] Starting mark_word_as_learned for user {telegram_id}, word {word}, level {level}")
    
    session = SessionLocal()
    try:
        # Get user and word in a single query
        query_start = time.time()
        result = session.execute(
            text("""
                WITH user_data AS (
                    SELECT id FROM users WHERE telegram_id = :telegram_id
                ),
                word_data AS (
                    SELECT id FROM words WHERE word = :word AND level = :level
                )
                INSERT INTO learned_words (user_id, word_id)
                SELECT u.id, w.id
                FROM user_data u, word_data w
                WHERE NOT EXISTS (
                    SELECT 1 FROM learned_words lw 
                    WHERE lw.user_id = u.id AND lw.word_id = w.id
                )
                RETURNING 1
            """),
            {"telegram_id": telegram_id, "word": word, "level": level}
        ).scalar()
        
        if result:
            session.commit()
            logger.info(f"Word '{word}' marked as learned for user {telegram_id}")
            return True
        return False
    except Exception as e:
        logger.error(f"Error marking word as learned: {e}")
        session.rollback()
        return False
    finally:
        session.close()
        logger.info(f"[PERF] Total mark_word_as_learned operation took {time.time() - start_time:.3f}s")

def mark_words_as_learned(telegram_id: int, words: list[dict]) -> bool:
    """Mark multiple words as learned for a user."""
    session = SessionLocal()
    try:
        # Get user first
        user = session.query(User).filter_by(telegram_id=telegram_id).first()
        if not user:
            logger.error(f"User with telegram_id {telegram_id} not found")
            return False

        # Prepare batch inserts
        learned_words = []
        for word_data in words:
            word_obj = session.query(Word).filter_by(word=word_data['word'], level=word_data['level']).first()
            if word_obj:
                # Check if already learned
                existing = session.query(LearnedWord).filter_by(
                    user_id=user.id,
                    word_id=word_obj.id
                ).first()
                if not existing:
                    learned_words.append(LearnedWord(user_id=user.id, word_id=word_obj.id))

        # Add all new learned words in a single transaction
        if learned_words:
            session.add_all(learned_words)
            session.commit()
            logger.info(f"Marked {len(learned_words)} words as learned for user {telegram_id}")
        return True
    except OperationalError as e:
        log_operational_error(e)
        session.rollback()
        return False
    except Exception as e:
        logger.error(f"Error marking words as learned: {str(e)}")
        session.rollback()
        return False
    finally:
        session.close()

# Add batch operations for marking words as learned
def mark_words_as_learned_batch(telegram_id: int, words: list[dict]) -> bool:
    """Mark multiple words as learned in a single transaction."""
    session = SessionLocal()
    try:
        # Get user first
        user = session.query(User).filter_by(telegram_id=telegram_id).first()
        if not user:
            logger.error(f"User with telegram_id {telegram_id} not found")
            return False

        # Get all word IDs in a single query
        word_ids = session.query(Word.id).filter(
            Word.word.in_([w['word'] for w in words]),
            Word.level.in_([w['level'] for w in words])
        ).all()
        word_ids = [w[0] for w in word_ids]

        # Get existing learned words
        existing = session.query(LearnedWord.word_id).filter(
            LearnedWord.user_id == user.id,
            LearnedWord.word_id.in_(word_ids)
        ).all()
        existing_ids = {w[0] for w in existing}

        # Create new learned words for non-existing ones
        new_learned_words = [
            LearnedWord(user_id=user.id, word_id=word_id)
            for word_id in word_ids
            if word_id not in existing_ids
        ]

        if new_learned_words:
            session.bulk_save_objects(new_learned_words)
            session.commit()
            logger.info(f"Marked {len(new_learned_words)} words as learned for user {telegram_id}")
        return True
    except Exception as e:
        logger.error(f"Error in batch marking words as learned: {e}")
        session.rollback()
        return False
    finally:
        session.close()

# Cache configuration
CACHE_TTL = 3600  # 1 hour
CACHE_SIZE = 1000  # Increased cache size

# Global cache for frequently accessed data
_word_cache = {}
_word_cache_timestamp = {}

def _get_cached_data(cache_key: str, ttl: int = CACHE_TTL) -> Optional[Dict]:
    """Get data from cache if it's not expired."""
    if cache_key in _word_cache:
        if time.time() - _word_cache_timestamp[cache_key] < ttl:
            return _word_cache[cache_key]
        else:
            del _word_cache[cache_key]
            del _word_cache_timestamp[cache_key]
    return None

def _set_cached_data(cache_key: str, data: Dict) -> None:
    """Set data in cache with timestamp."""
    _word_cache[cache_key] = data
    _word_cache_timestamp[cache_key] = time.time()

@lru_cache(maxsize=CACHE_SIZE)
def get_words_by_level_cached(level: str) -> List[Dict]:
    """Fetch and cache words for a specific level."""
    start_time = time.time()
    logger.info(f"[PERF] Starting get_words_by_level_cached for level {level}")
    
    cache_key = f"words_level_{level}"
    cached_data = _get_cached_data(cache_key)
    if cached_data:
        logger.info(f"[PERF] Cache hit for level {level}, took {time.time() - start_time:.3f}s")
        return cached_data
    
    with get_db() as session:
        try:
            query_start = time.time()
            result = session.execute(
                text("""
                    /*+ INDEX(words idx_words_level) */
                    SELECT word, translation, transcription, example 
                    FROM words 
                    WHERE level = :level
                    ORDER BY word
                """),
                {"level": level}
            ).fetchall()
            logger.info(f"[PERF] Database query took {time.time() - query_start:.3f}s")
            
            process_start = time.time()
            words = [
                {"word": row[0], "translation": row[1], "transcription": row[2], "example": row[3]}
                for row in result
            ]
            logger.info(f"[PERF] Data processing took {time.time() - process_start:.3f}s")
            
            _set_cached_data(cache_key, words)
            logger.info(f"[PERF] Total get_words_by_level_cached operation took {time.time() - start_time:.3f}s")
            return words
        except Exception as e:
            logger.error(f"Error fetching words for level {level}: {e}")
            return []

@lru_cache(maxsize=CACHE_SIZE)
def get_learned_words_cached(telegram_id: int) -> Dict[str, List[str]]:
    """Get cached learned words for a user."""
    start_time = time.time()
    logger.info(f"[PERF] Starting get_learned_words_cached for user {telegram_id}")
    
    cache_key = f"learned_words_{telegram_id}"
    cached_data = _get_cached_data(cache_key)
    if cached_data:
        logger.info(f"[PERF] Cache hit for user {telegram_id}, took {time.time() - start_time:.3f}s")
        return cached_data
    
    with get_db() as session:
        try:
            query_start = time.time()
            result = session.execute(
                text("""
                    /*+ INDEX(learned_words idx_learned_words_user_word) */
                    SELECT w.level, w.word
                    FROM learned_words lw
                    JOIN words w ON w.id = lw.word_id
                    JOIN users u ON u.id = lw.user_id
                    WHERE u.telegram_id = :telegram_id
                    ORDER BY w.level, w.word
                """),
                {"telegram_id": telegram_id}
            ).fetchall()
            logger.info(f"[PERF] Database query took {time.time() - query_start:.3f}s")
            
            process_start = time.time()
            words_by_level = {}
            for level, word in result:
                if level not in words_by_level:
                    words_by_level[level] = []
                words_by_level[level].append(word)
            logger.info(f"[PERF] Data processing took {time.time() - process_start:.3f}s")
            
            _set_cached_data(cache_key, words_by_level)
            logger.info(f"[PERF] Total get_learned_words_cached operation took {time.time() - start_time:.3f}s")
            return words_by_level
        except Exception as e:
            logger.error(f"Error getting learned words for user {telegram_id}: {e}")
            return {}

def invalidate_cache(telegram_id: int = None, level: str = None) -> None:
    """Invalidate cache entries."""
    if telegram_id:
        cache_key = f"learned_words_{telegram_id}"
        if cache_key in _word_cache:
            del _word_cache[cache_key]
            del _word_cache_timestamp[cache_key]
    
    if level:
        cache_key = f"words_level_{level}"
        if cache_key in _word_cache:
            del _word_cache[cache_key]
            del _word_cache_timestamp[cache_key]

def get_learned_words(telegram_id: int) -> dict:
    """Get all learned words for a user grouped by level."""
    session = SessionLocal()
    try:
        logger.info(f"Attempting to get learned words for user {telegram_id}")
        user = session.query(User).filter(User.telegram_id == telegram_id).first()
        if not user:
            logger.error(f"User {telegram_id} not found in database")
            return {}

        # Get learned words with their related word objects
        learned_words = session.query(LearnedWord, Word).join(
            Word, LearnedWord.word_id == Word.id
        ).filter(
            LearnedWord.user_id == user.id
        ).all()

        logger.info(f"Found {len(learned_words)} learned words for user {user.id}")

        # Group words by level
        words_by_level = {}
        for _, word in learned_words:
            if word.level not in words_by_level:
                words_by_level[word.level] = []
            words_by_level[word.level].append(word.word)

        logger.info(f"Grouped words by level: {words_by_level}")
        return words_by_level
    except OperationalError as e:
        log_operational_error(e)
        raise
    except Exception as e:
        logger.error(f"Error in get_learned_words: {e}")
        return {}
    finally:
        session.close()

def get_word_by_word_and_level(word: str, level: str) -> Optional[Dict]:
    """Get a specific word by word and level with optimized query."""
    cache_key = f"word_{word}_{level}"
    cached_data = _get_cached_data(cache_key)
    if cached_data:
        return cached_data
    
    with get_db() as session:
        try:
            result = session.execute(
                text("""
                    /*+ INDEX(words idx_words_word_level) */
                    SELECT word, translation, transcription, example, example_translation
                    FROM words 
                    WHERE word = :word AND level = :level
                """),
                {"word": word, "level": level}
            ).fetchone()
            
            if result:
                word_data = {
                    'word': result[0],
                    'translation': result[1],
                    'transcription': result[2],
                    'example': result[3],
                    'example_translation': result[4]
                }
                _set_cached_data(cache_key, word_data)
                return word_data
            return None
        except Exception as e:
            logger.error(f"Error getting word {word} for level {level}: {e}")
            return None

def delete_learned_words(telegram_id: int) -> bool:
    """Delete all learned words for a user."""
    session = SessionLocal()
    try:
        logger.info(f"Attempting to delete learned words for user {telegram_id}")
        user = session.query(User).filter(User.telegram_id == telegram_id).first()
        if not user:
            logger.error(f"User {telegram_id} not found in database")
            return False

        # Delete all learned words for the user
        session.query(LearnedWord).filter(LearnedWord.user_id == user.id).delete()
        session.commit()
        logger.info(f"Successfully deleted all learned words for user {user.id}")
        return True
    except OperationalError as e:
        log_operational_error(e)
        session.rollback()
        return False
    except Exception as e:
        logger.error(f"Error deleting learned words for user {telegram_id}: {e}")
        session.rollback()
        return False
    finally:
        session.close()

def is_word_learned(telegram_id: int, word: str, level: str) -> bool:
    """Check if a word is learned with optimized query."""
    cache_key = f"learned_{telegram_id}_{word}_{level}"
    cached_data = _get_cached_data(cache_key)
    if cached_data is not None:
        return cached_data
    
    with get_db() as session:
        try:
            result = session.execute(
                text("""
                    /*+ INDEX(learned_words idx_learned_words_user_word) */
                    SELECT 1 
                    FROM learned_words lw
                    JOIN words w ON w.id = lw.word_id
                    JOIN users u ON u.id = lw.user_id
                    WHERE u.telegram_id = :telegram_id 
                    AND w.word = :word 
                    AND w.level = :level
                    LIMIT 1
                """),
                {
                    "telegram_id": telegram_id,
                    "word": word,
                    "level": level
                }
            ).scalar()
            
            is_learned = result is not None
            _set_cached_data(cache_key, is_learned)
            return is_learned
        except Exception as e:
            logger.error(f"Error checking if word is learned: {e}")
            return False