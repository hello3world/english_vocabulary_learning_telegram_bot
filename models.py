from sqlalchemy import Column, Integer, String, DateTime, Boolean, ForeignKey
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime

# Create base class for declarative models
Base = declarative_base()

class User(Base):
    """User model for storing user information."""
    __tablename__ = 'users'
    
    id = Column(Integer, primary_key=True)
    telegram_id = Column(Integer, unique=True, nullable=False)
    username = Column(String)
    first_name = Column(String)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    learned_words = relationship("LearnedWord", back_populates="user", cascade="all, delete-orphan")

class Word(Base):
    """Model for storing words."""
    __tablename__ = 'words'
    
    id = Column(Integer, primary_key=True)
    word = Column(String, unique=True, nullable=False)
    transcription = Column(String)
    translation = Column(String)
    example = Column(String)
    example_translation = Column(String)
    level = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    
    learned_by = relationship("LearnedWord", back_populates="word", cascade="all, delete-orphan")

class LearnedWord(Base):
    """Model for storing learned words."""
    __tablename__ = 'learned_words'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    word_id = Column(Integer, ForeignKey('words.id', ondelete='CASCADE'), nullable=False)
    learned_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    
    user = relationship("User", back_populates="learned_words")
    word = relationship("Word", back_populates="learned_by")
