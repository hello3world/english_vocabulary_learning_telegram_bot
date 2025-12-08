import asyncio
import logging
import os
from typing import Dict, List, Optional
import signal
from functools import lru_cache
from filelock import FileLock
import atexit
import sys
import psutil
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    CallbackQuery,
    FSInputFile
)
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from dotenv import load_dotenv
from database import (
    get_or_create_user,
    mark_word_as_learned,
    get_learned_words,
    is_word_learned,
    get_words_by_level_cached,
    get_word_by_word_and_level,
    delete_learned_words,
    get_learned_words_cached
)

# Load environment variables
load_dotenv()

# Environment configuration
ENV = os.getenv("ENV", "PROD")  # Default to PROD
DATABASE_URL = os.getenv('DATABASE_URL_PROD')

if not DATABASE_URL:
    raise ValueError("No DATABASE_URL_PROD provided. Set DATABASE_URL_PROD environment variable")

# Configure logging with environment info
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(levelname)s] - %(name)s - (%(env)s) - %(message)s',
    handlers=[
        logging.FileHandler('bot.log'),
        logging.StreamHandler()
    ]
)

# Add environment to logger's extra fields
logger = logging.getLogger(__name__)
logger = logging.LoggerAdapter(logger, {"env": ENV})

# Load token from environment variable
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
if not TOKEN:
    raise ValueError("No token provided. Set TELEGRAM_BOT_TOKEN environment variable")

logger.info(f"Starting bot in {ENV} environment using database: {DATABASE_URL}")

# Available levels
LEVELS = ['Beginner', 'Elementary', 'Intermediate', 'Upper-Intermediate', 'Advanced']

# Add this after LEVELS definition
current_word_indices = {}  # Dictionary to store current word index for each user

# Initialize router
router = Router()

# Add new state for learned words
class LearningStates(StatesGroup):
    """States for the learning process."""
    choosing_level = State()
    studying_words = State()
    viewing_translation = State()
    viewing_learned = State()
    viewing_dictionary = State()
    choosing_option = State()  # Add this new state

# Add new state for language selection
class LanguageStates(StatesGroup):
    """States for language selection."""
    choosing_language = State()

# Add new state for welcome page
class WelcomeStates(StatesGroup):
    """States for welcome page."""
    welcome = State()

# Add language dictionary
LANGUAGES = {
    'en': {
        'welcome_page': "👋 Welcome to LexiGo Bot, {name}!\n\nHi! I'm Natasha, and this is Shprot — my helpful cat 🐱 Together, we'll help you remember English words. Just mark the ones you've learned — and grow more confident step by step!",
        'start_button': "🚀 Start",
        'welcome': "Choose an option below to begin:",
        'welcome_message': "Choose an option below to begin:",
        'study_words': "📚 Study Words",
        'view_dictionary': "📖 View Dictionary",
        'learned_words': "✅ Learned Words",
        'cancel_progress': "❌ Cancel Progress",
        'reset_progress': "🔄 Reset Progress",
        'select_level': "Select your English level:",
        'back': "⬅️ Back",
        'main_menu': "⬅️ Main Menu",
        'show_translation': "👀 Show Translation",
        'mark_learned': "✅ Mark as Learned",
        'next_word': "🔄 Next Word",
        'return': "⬅️ Return",
        'no_words': "No words available for {} level yet.",
        'select_language': "Select your language:",
        'language_changed': "✅ Language changed successfully!",
        'select_dictionary_level': "Select level to view dictionary:",
        'dictionary_level': "📚 Dictionary - Level {}:",
        'learned_words_level': "📚 Your Learned Words - Level {}:",
        'return_to_menu': "⬅️ Return to Menu",
        'word_label': "Word",
        'transcription_label': "Transcription",
        'example_label': "Example",
        'progress_label': "Progress",
        'level_label': "Level",
        'status_label': "Status",
        'learned_status': "✅ Learned",
        'completion_message': (
            "🎉 Congratulations! You've learned all words at {level} level!\n"
            "📊 Final Progress: {progress}%\n\n"
            "You can view your learned words in the 'Learned Words' section or choose another level to study."
        ),
        'reset_warning': (
            "⚠️ Warning: You are about to reset all your progress!\n\n"
            "This will:\n"
            "• Delete all your learned words\n"
            "• Reset all your progress tracking\n"
            "• This action cannot be undone\n\n"
            "Are you sure you want to continue?"
        ),
        'donate_message': "Thank you for choosing to support the project! Your support keeps the bot running smoothly, learning, and improving every day. Click the button below to show your support — every contribution matters and is truly appreciated ",
        'donate_button': "💖 Donate on Boosty",
        'last_word_warning': "⚠️ This is the last word for this level!",
        'progress_reset_success': "✅ Your progress has been reset successfully. You can start fresh now!",
        'show_progress': "📊 Show Progress",
        'words_learned': "Words Learned",
        'links_title': '🔗 <b>Useful bots and channels:</b>',
    },
    'ru': {
        'welcome_page': "👋 Добро пожаловать в LexiGo Bot, {name}!\n\nПривет! Я Наташа, а это Шпрот — мой кот-помощник 🐱 Мы вместе поможем тебе запоминать английские слова. Отмечай выученные — и шаг за шагом становись увереннее!",
        'start_button': "🚀 Начать",
        'welcome': "Выберите опцию ниже, чтобы начать:",
        'welcome_message': "Выберите опцию ниже, чтобы начать:",
        'study_words': "📚 Изучать слова",
        'view_dictionary': "📖 Словарь",
        'learned_words': "✅ Выученные слова",
        'cancel_progress': "❌ Сбросить прогресс",
        'reset_progress': "🔄 Сбросить прогресс",
        'select_level': "Выберите ваш уровень английского:",
        'back': "⬅️ Назад",
        'main_menu': "⬅️ Главное меню",
        'show_translation': "👀 Показать перевод",
        'mark_learned': "✅ Отметить как выученное",
        'next_word': "🔄 Следующее слово",
        'return': "⬅️ Вернуться",
        'no_words': "Нет доступных слов для уровня {}.",
        'select_language': "Выберите язык:",
        'language_changed': "✅ Язык успешно изменен!",
        'select_dictionary_level': "Выберите уровень для просмотра словаря:",
        'dictionary_level': "📚 Словарь - Уровень {}:",
        'learned_words_level': "📚 Ваши выученные слова - Уровень {}:",
        'return_to_menu': "⬅️ Вернуться в меню",
        'word_label': "Слово",
        'transcription_label': "Транскрипция",
        'example_label': "Пример",
        'progress_label': "Прогресс",
        'level_label': "Уровень",
        'status_label': "Статус",
        'learned_status': "✅ Выучено",
        'completion_message': (
            "🎉 Поздравляем! Вы выучили все слова на уровне {level}!\n"
            "📊 Итоговый прогресс: {progress}%\n\n"
            "Вы можете посмотреть выученные слова в разделе 'Выученные слова' или выбрать другой уровень для изучения."
        ),
        'reset_warning': (
            "⚠️ Внимание: Вы собираетесь сбросить весь прогресс!\n\n"
            "Это действие:\n"
            "• Удалит все выученные слова\n"
            "• Сбросит весь прогресс обучения\n"
            "• Это действие нельзя отменить\n\n"
            "Вы уверены, что хотите продолжить?"
        ),
        'donate_message': "Спасибо, что решили поддержать проект! Ваша поддержка помогает боту работать стабильно, развиваться и становиться лучше каждый день. Нажмите кнопку ниже, чтобы оказать поддержку — любая сумма важна и очень ценится",
        'donate_button': "💖 Поддержать на Boosty",
        'last_word_warning': "⚠️ Это последнее слово для данного уровня!",
        'progress_reset_success': "✅ Ваш прогресс успешно сброшен. Можете начать заново!",
        'show_progress': "📊 Показать прогресс",
        'words_learned': "Выучено слов",
        'links_title': '🔗 <b>Полезные боты и каналы:</b>',
    }
}

# Add user language storage
user_languages = {}

def get_user_language(user_id: int) -> str:
    """Get user's language preference."""
    return user_languages.get(user_id, 'en')

def get_text(key: str, user_id: int) -> str:
    """Get localized text for the given key."""
    lang = get_user_language(user_id)
    return LANGUAGES[lang].get(key, LANGUAGES['en'][key])

@lru_cache(maxsize=128)
def get_cached_words_by_level(level: str) -> List[Dict[str, str]]:
    """Fetch words for a level with caching."""
    return get_words_by_level_cached(level)

@lru_cache(maxsize=128)
def get_cached_learned_words(user_id: int) -> Dict[str, List[str]]:
    """Get cached learned words for a user."""
    return get_learned_words_cached(user_id)

def get_next_word(level: str, user_id: int) -> Optional[Dict[str, str]]:
    """Get next word for the given level with optimized query."""
    words = get_cached_words_by_level(level)
    if not words:
        return None
        
    # Initialize or get current index for this user and level
    if user_id not in current_word_indices:
        current_word_indices[user_id] = {}
    if level not in current_word_indices[user_id]:
        current_word_indices[user_id][level] = 0
        
    # Get current word
    current_index = current_word_indices[user_id][level]
    max_attempts = len(words)  # Prevent infinite loop
    attempts = 0
    
    # Get all learned words for the user at once using cached data
    learned_words = get_cached_learned_words(user_id)
    level_learned = set(learned_words.get(level, []))
    
    while attempts < max_attempts:
        if current_index >= len(words):
            current_index = 0
            
        word = words[current_index]
        # Check if word is already learned using cached data
        if word['word'] not in level_learned:
            # Increment index for next call
            current_word_indices[user_id][level] = (current_index + 1) % len(words)
            return word
            
        current_index += 1
        attempts += 1
        
    return None  # All words are learned

def split_long_text(text: str, max_length: int = 4096) -> List[str]:
    """Split text into chunks not exceeding max_length."""
    parts = []
    while len(text) > max_length:
        split_idx = text.rfind('\n', 0, max_length)
        if split_idx == -1:
            split_idx = max_length
        parts.append(text[:split_idx])
        text = text[split_idx:].lstrip()
    parts.append(text)
    return parts

@router.callback_query(F.data == "dictionary")
async def process_dictionary(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle dictionary button press."""
    try:
        user_id = callback.from_user.id
        logger.info(f"User {user_id} pressed View Dictionary button")
        
        # Create keyboard with levels
        keyboard = [
            [InlineKeyboardButton(text=level, callback_data=f"dictionary_level_{level}")]
            for level in LEVELS
        ]
        # Add Return to Menu button
        keyboard.append([InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")])
        
        try:
            # Send image with text using FSInputFile
            photo = FSInputFile("images/dictionary.png")
            new_message = await callback.message.answer_photo(
                photo=photo,
                caption=get_text('select_dictionary_level', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            # Delete old message only after successfully sending the new one
            await callback.message.delete()
            await state.set_state(LearningStates.viewing_dictionary)
            logger.info(f"Dictionary level selection shown to user {user_id}")
            
        except TimeoutError as e:
            logger.error(f"Timeout error while sending photo to user {user_id}: {e}")
            # Send text-only message as fallback
            await callback.message.answer(
                get_text('select_dictionary_level', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            await callback.message.delete()
            await state.set_state(LearningStates.viewing_dictionary)
            
    except Exception as e:
        logger.error(f"Error showing dictionary levels to user {user_id}: {e}")
        try:
            # Try to send a new message instead of using callback.answer
            await callback.message.answer("❌ Error showing dictionary levels. Please try again.")
        except Exception as inner_e:
            logger.error(f"Error sending error message to user {user_id}: {inner_e}")

@router.callback_query(F.data.startswith("dictionary_level_"))
async def process_dictionary_level(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle dictionary level selection."""
    try:
        user_id = callback.from_user.id
        level = callback.data.split('_')[2]
        logger.info(f"User {user_id} selected dictionary level: {level}")
        
        # Get words for the selected level
        words = get_words_by_level_cached(level)
        if not words:
            # Send new message instead of editing
            await callback.message.answer(
                f"{get_text('no_words', user_id).format(level)}",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text('back', user_id), callback_data="dictionary")],
                    [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
                ])
            )
            # Delete previous message with image
            await callback.message.delete()
            return
            
        # Create message with words for selected level
        message = f"{get_text('dictionary_level', user_id).format(level)}\n\n"
        current_length = len(message)
        max_length = 4000  # Telegram's limit is 4096, but we'll use 4000 to be safe
        
        # Split words into chunks
        chunks = []
        current_chunk = message
        
        for word in words:
            word_text = f"📝 {word['word']} - {word['translation']}\n🔊 [{word['transcription']}]\n\n"
            
            if len(current_chunk) + len(word_text) > max_length:
                chunks.append(current_chunk)
                current_chunk = word_text
            else:
                current_chunk += word_text
        
        if current_chunk:
            chunks.append(current_chunk)
            
        # Send first chunk with keyboard
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=get_text('back', user_id), callback_data="dictionary")],
            [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
        ])
        
        # Send new message instead of editing
        await callback.message.answer(chunks[0], reply_markup=keyboard)
        # Delete previous message with image
        await callback.message.delete()
        
        # Send remaining chunks as new messages
        for i, chunk in enumerate(chunks[1:], 1):
            # Add keyboard only to the last message
            if i == len(chunks) - 1:
                keyboard = InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text('back', user_id), callback_data="dictionary")],
                    [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
                ])
                await callback.message.answer(chunk, reply_markup=keyboard)
            else:
                await callback.message.answer(chunk)
            
        logger.info(f"Dictionary shown for level {level} to user {user_id} (split into {len(chunks)} parts)")
    except Exception as e:
        logger.error(f"Error showing dictionary for level {level} to user {user_id}: {e}")
        await callback.answer("❌ Error showing dictionary", show_alert=True)

@router.message(Command("language"))
async def cmd_language(message: Message, state: FSMContext) -> None:
    """Handle the /language command."""
    user_id = message.from_user.id
    logger.info(f"User {user_id} requested language change")
    
    try:
        # Create keyboard for language selection
        keyboard = [
            [InlineKeyboardButton(text="🇷🇺 Русский", callback_data="lang_ru")],
            [InlineKeyboardButton(text="🇬🇧 English", callback_data="lang_en")],
            [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
        ]
        
        await message.answer(
            get_text('select_language', user_id),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
        )
        await state.set_state(LanguageStates.choosing_language)
        logger.info(f"Language selection menu shown to user {user_id}")
    except Exception as e:
        logger.error(f"Error showing language selection to user {user_id}: {e}")

@router.callback_query(F.data.startswith("lang_"))
async def process_language_selection(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle language selection."""
    user_id = callback.from_user.id
    language = callback.data.split('_')[1]
    logger.info(f"User {user_id} selected language: {language}")
    
    try:
        # Save user's language preference
        user_languages[user_id] = language
        
        # Create keyboard for main menu
        keyboard = [
            [InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study")],
            [InlineKeyboardButton(text=get_text('view_dictionary', user_id), callback_data="dictionary")],
            [InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")],
            [InlineKeyboardButton(text=get_text('cancel_progress', user_id), callback_data="cancel_progress")]
        ]
        
        await callback.message.edit_text(
            get_text('language_changed', user_id),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
        )
        await state.clear()
        logger.info(f"Language changed to {language} for user {user_id}")
    except Exception as e:
        logger.error(f"Error changing language for user {user_id}: {e}")

@router.message(Command("start"))
async def cmd_start(message: Message, state: FSMContext) -> None:
    """Handle the /start command."""
    user_id = message.from_user.id
    username = message.from_user.username or "User"
    first_name = message.from_user.first_name or username
    logger.info(f"User {user_id} started the bot")
    
    try:
        # Create or get user in database
        user = get_or_create_user(user_id, username, first_name)  # Update to include first_name
        logger.info(f"User {user_id} created/retrieved from database")
        
        # Use first_name from the database
        name = user.first_name or username
        
        # Send welcome image using FSInputFile
        try:
            photo = FSInputFile("images/girl.jpg")
            await message.answer_photo(
                photo=photo,
                caption=get_text('welcome_page', user_id).format(name=name),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text('start_button', user_id), callback_data="start_main")]
                ])
            )
            await state.set_state(WelcomeStates.welcome)
            logger.info(f"Welcome page with photo shown to user {user_id}")
        except FileNotFoundError:
            logger.error(f"Cat image not found for user {user_id}")
            # Fallback to text-only message if image not found
            await message.answer(
                text=get_text('welcome_page', user_id).format(name=name),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text('start_button', user_id), callback_data="start_main")]
                ])
            )
            await state.set_state(WelcomeStates.welcome)
    except Exception as e:
        logger.error(f"Error sending welcome page to user {user_id}: {e}")
        # Send error message to user
        await message.answer(
            "Sorry, something went wrong. Please try again later or contact support."
        )

@router.callback_query(F.data == "start_main")
async def process_start_main(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle start button press to show main menu."""
    user_id = callback.from_user.id
    logger.info(f"User {user_id} pressed Start button")
    
    try:
        # Create main menu keyboard
        keyboard = [
            [InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study")],
            [InlineKeyboardButton(text=get_text('view_dictionary', user_id), callback_data="dictionary")],
            [InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")],
            [InlineKeyboardButton(text=get_text('cancel_progress', user_id), callback_data="cancel_progress")]
        ]
        
        # Send new message instead of editing
        await callback.message.answer(
            get_text('welcome', user_id),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
        )
        # Delete the original message with photo
        await callback.message.delete()
        
        await state.set_state(LearningStates.choosing_level)
        logger.info(f"Main menu shown to user {user_id}")
        # Answer the callback to remove loading state
        await callback.answer()
    except Exception as e:
        logger.error(f"Error showing main menu to user {user_id}: {e}")
        await callback.answer("Error showing main menu. Please try again.", show_alert=True)

@router.message(Command("stop"))
async def cmd_stop(message: Message, state: FSMContext) -> None:
    """Handle the /stop command."""
    user_id = message.from_user.id
    logger.info(f"User {user_id} requested to stop the session")
    
    try:
        await state.clear()
        await message.answer("Study session stopped. Use /start to begin a new session.")
        logger.info(f"Stop message sent to user {user_id}")
    except Exception as e:
        logger.error(f"Error sending stop message to user {user_id}: {e}")

@router.callback_query(F.data == "study")
async def process_study(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle study button press."""
    try:
        user_id = callback.from_user.id
        logger.info(f"User {user_id} pressed Study Words button")
        
        # Create keyboard with levels
        keyboard = [
            [InlineKeyboardButton(text=level, callback_data=f"level_{level}")]
            for level in LEVELS
        ]
        # Add Return to Menu button
        keyboard.append([InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")])
        
        try:
            # Send image with text using FSInputFile
            photo = FSInputFile("images/words_learning.png")
            new_message = await callback.message.answer_photo(
                photo=photo,
                caption=get_text('select_level', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            # Delete old message only after successfully sending the new one
            await callback.message.delete()
            await state.set_state(LearningStates.choosing_level)
            logger.info(f"Level selection shown to user {user_id}")
            
        except TimeoutError as e:
            logger.error(f"Timeout error while sending photo to user {user_id}: {e}")
            # Send text-only message as fallback
            await callback.message.answer(
                get_text('select_level', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            await callback.message.delete()
            await state.set_state(LearningStates.choosing_level)
            
    except Exception as e:
        logger.error(f"Error showing level selection to user {user_id}: {e}")
        try:
            # Try to send a new message instead of using callback.answer
            await callback.message.answer("❌ Error showing level selection. Please try again.")
        except Exception as inner_e:
            logger.error(f"Error sending error message to user {user_id}: {inner_e}")

def calculate_progress(user_id: int, level: str) -> float:
    """Calculate learning progress for a specific level."""
    try:
        # Get total words for level
        total_words = len(get_words_by_level_cached(level))
        if total_words == 0:
            return 0.0
            
        # Get learned words for level
        learned_words = get_learned_words(user_id)
        level_learned = len(learned_words.get(level, []))
        
        # Calculate percentage
        progress = (level_learned / total_words) * 100
        return round(progress, 1)
    except Exception as e:
        logger.error(f"Error calculating progress: {e}")
        return 0.0

@router.callback_query(F.data.startswith("level_"))
async def process_level_selection(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle level selection."""
    user_id = callback.from_user.id
    level = callback.data.split('_')[1]
    logger.info(f"User {user_id} selected level: {level}")
    
    try:
        await state.update_data(level=level)
        word = get_next_word(level, user_id)
        
        if word:
            # Calculate progress
            progress = calculate_progress(user_id, level)
            
            # Create keyboard for word card
            keyboard = [
                [InlineKeyboardButton(
                    text=get_text('show_translation', user_id),
                    callback_data=f"translate_{level}_{word['word']}"
                )],
                [InlineKeyboardButton(
                    text=get_text('mark_learned', user_id),
                    callback_data=f"learned_{level}_{word['word']}"
                )],
                [InlineKeyboardButton(
                    text=get_text('next_word', user_id),
                    callback_data=f"next_{level}"
                )],
                [InlineKeyboardButton(
                    text=get_text('return', user_id),
                    callback_data="study"
                )]
            ]
            
            # Translate labels dynamically
            text = (
                f"📝 {get_text('word_label', user_id)}: {word['word']}\n"
                f"🔊 {get_text('transcription_label', user_id)}: {word['transcription']}\n"
                f"📋 {get_text('example_label', user_id)}: {word['example']}\n"
                f"📊 {get_text('progress_label', user_id)}: {progress}%"
            )
            
            # Send new message instead of editing
            await callback.message.answer(
                text,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            # Delete the previous message with image
            await callback.message.delete()
            
            await state.set_state(LearningStates.studying_words)
            logger.info(f"Word card shown to user {user_id}: {word['word']}")
        else:
            # Send new message for no words case
            await callback.message.answer(
                f"{get_text('no_words', user_id).format(level)}",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text=get_text('back', user_id), callback_data="study")]
                ])
            )
            # Delete the previous message with image
            await callback.message.delete()
            
            await state.clear()
            logger.warning(f"No words available for user {user_id} at level {level}")
    except Exception as e:
        logger.error(f"Error processing level selection for user {user_id}: {e}")

@router.callback_query(F.data.startswith("translate_"))
async def process_translation(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle translation request."""
    user_id = callback.from_user.id
    _, level, word = callback.data.split('_', 2)
    logger.info(f"User {user_id} requested translation for word: {word}")
    
    try:
        word_data = get_word_by_word_and_level(word, level)
        
        if word_data:
            # Calculate progress using cached data
            learned_words = get_cached_learned_words(user_id)
            level_learned = len(learned_words.get(level, []))
            total_words = len(get_cached_words_by_level(level))
            progress = round((level_learned / total_words) * 100, 1) if total_words > 0 else 0
            
            # Create keyboard
            keyboard = [
                [InlineKeyboardButton(
                    text=get_text('mark_learned', user_id),
                    callback_data=f"learned_{level}_{word}"
                )],
                [InlineKeyboardButton(
                    text=get_text('next_word', user_id),
                    callback_data=f"next_{level}"
                )],
                [InlineKeyboardButton(
                    text=get_text('return', user_id),
                    callback_data="study"
                )]
            ]
            
            text = (
                f"📝 {get_text('word_label', user_id)}: {word_data['word']}\n"
                f"🔊 {get_text('transcription_label', user_id)}: {word_data['transcription']}\n"
                f"🔄 Translation: {word_data['translation']}\n\n"
                f"📋 {get_text('example_label', user_id)}: {word_data['example']}\n"
                f"🔄 Example translation: {word_data.get('example_translation', 'Translation not available')}\n"
                f"📊 {get_text('progress_label', user_id)}: {progress}%"
            )
            
            await callback.message.edit_text(
                text,
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            await state.set_state(LearningStates.viewing_translation)
            logger.info(f"Translation shown to user {user_id} for word: {word}")
    except Exception as e:
        logger.error(f"Error showing translation to user {user_id}: {e}")

@router.callback_query(F.data.startswith("learned_") & ~F.data.startswith("learned_words") & ~F.data.startswith("learned_level_"))
async def process_mark_as_learned(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle marking word as learned with optimized database operations."""
    try:
        user_id = callback.from_user.id
        # Split the callback data properly
        parts = callback.data.split('_')
        if len(parts) < 3:
            logger.error(f"Invalid callback data format: {callback.data}")
            await callback.answer("❌ Error processing request", show_alert=True)
            return
            
        level = parts[1]
        word = parts[2]
        
        logger.info(f"User {user_id} marking word '{word}' as learned for level {level}")
        
        if mark_word_as_learned(user_id, word, level):
            # Clear both caches to ensure fresh data
            get_cached_learned_words.cache_clear()
            get_learned_words_cached.cache_clear()
            logger.info(f"Cache cleared for learned words after marking word as learned")
            
            # Show brief confirmation
            await callback.answer("✅ Word marked as learned!", show_alert=False)
            
            # Get next word immediately
            next_word = get_next_word(level, user_id)
            if next_word:
                # Create keyboard for next word
                keyboard = [
                    [InlineKeyboardButton(
                        text=get_text('show_translation', user_id),
                        callback_data=f"translate_{level}_{next_word['word']}"
                    )],
                    [InlineKeyboardButton(
                        text=get_text('mark_learned', user_id),
                        callback_data=f"learned_{level}_{next_word['word']}"
                    )],
                    [InlineKeyboardButton(
                        text=get_text('next_word', user_id),
                        callback_data=f"next_{level}"
                    )],
                    [InlineKeyboardButton(
                        text=get_text('show_progress', user_id),
                        callback_data=f"progress_{level}"
                    )],
                    [InlineKeyboardButton(
                        text=get_text('return', user_id),
                        callback_data="study"
                    )]
                ]
                
                text = (
                    f"📝 {get_text('word_label', user_id)}: {next_word['word']}\n"
                    f"🔊 {get_text('transcription_label', user_id)}: {next_word['transcription']}\n"
                    f"📋 {get_text('example_label', user_id)}: {next_word['example']}"
                )
                
                await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard))
                await state.set_state(LearningStates.studying_words)
                logger.info(f"Next word shown after marking as learned for user {user_id}")
            else:
                # Show completion message if no more words
                learned_words = get_learned_words(user_id)  # Use fresh data from database
                level_learned = len(learned_words.get(level, []))
                total_words = len(get_cached_words_by_level(level))
                progress = round((level_learned / total_words) * 100, 1) if total_words > 0 else 0
                
                completion_message = get_text('completion_message', user_id).format(level=level, progress=progress)
                
                try:
                    # Send completion image with message
                    photo = FSInputFile("images/certificate.png")
                    await callback.message.answer_photo(
                        photo=photo,
                        caption=completion_message,
                        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study")],
                            [InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")],
                            [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
                        ])
                    )
                    # Delete the previous message
                    await callback.message.delete()
                    await state.clear()
                    logger.info(f"Completion message with certificate shown to user {user_id}")
                    
                except Exception as e:
                    logger.error(f"Error sending certificate image to user {user_id}: {e}")
                    # Fallback to text-only completion message
                    await callback.message.answer(
                        completion_message,
                        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                            [InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study")],
                            [InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")],
                            [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
                        ])
                    )
                    await callback.message.delete()
        else:
            await callback.answer("Failed to mark word as learned. Please try again.", show_alert=True)
            
    except Exception as e:
        logger.error(f"Error marking word as learned for user {user_id}: {e}")
        await callback.answer("Error occurred while marking word as learned.", show_alert=True)

@router.callback_query(F.data.startswith("progress_"))
async def process_show_progress(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle showing progress for a specific level."""
    try:
        user_id = callback.from_user.id
        level = callback.data.split('_')[1]
        logger.info(f"User {user_id} requested progress for level {level}")
        
        # Clear cache to ensure fresh data
        get_cached_learned_words.cache_clear()
        get_learned_words_cached.cache_clear()
        
        # Force database refresh by getting fresh data
        learned_words = get_learned_words(user_id)  # This bypasses cache
        level_learned = len(learned_words.get(level, []))
        total_words = len(get_cached_words_by_level(level))
        progress = round((level_learned / total_words) * 100, 1) if total_words > 0 else 0
        
        # Show progress message
        progress_message = (
            f"📊 {get_text('progress_label', user_id)}: {progress}%\n"
            f"✅ {get_text('words_learned', user_id)}: {level_learned}/{total_words}"
        )
        
        await callback.answer(progress_message, show_alert=True)
        logger.info(f"Progress shown for level {level} to user {user_id}")
    except Exception as e:
        logger.error(f"Error showing progress for level {level} to user {user_id}: {e}")
        await callback.answer("❌ Error showing progress", show_alert=True)

@router.callback_query(F.data == "learned_words")
async def process_learned_words(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle learned words button press."""
    try:
        user_id = callback.from_user.id
        logger.info(f"User {user_id} pressed Learned Words button")
        
        # Create keyboard with levels
        keyboard = [
            [InlineKeyboardButton(text=level, callback_data=f"learned_level_{level}")]
            for level in LEVELS
        ]
        # Add Return to Menu button
        keyboard.append([InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")])
        
        try:
            # Send image with level selection
            photo = FSInputFile("images/progress.png")
            new_message = await callback.message.answer_photo(
                photo=photo,
                caption=get_text('select_dictionary_level', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            # Delete old message
            await callback.message.delete()
            
            await state.set_state(LearningStates.viewing_learned)
            logger.info(f"Learned words level selection shown to user {user_id}")
            
        except Exception as e:
            logger.error(f"Error sending progress image to user {user_id}: {e}")
            # Fallback to text-only message
            await callback.message.edit_text(
                get_text('select_dictionary_level', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            
    except Exception as e:
        logger.error(f"Error showing learned words levels to user {user_id}: {e}")
        await callback.answer("❌ Error showing learned words levels", show_alert=True)

@router.callback_query(F.data.startswith("learned_level_"))
async def process_learned_words_level(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle learned words level selection."""
    try:
        user_id = callback.from_user.id
        parts = callback.data.split('_')
        if len(parts) < 3:
            logger.error(f"Invalid callback data format: {callback.data}")
            await callback.answer("❌ Error processing request", show_alert=True)
            return
            
        level = parts[2]
        logger.info(f"User {user_id} selected learned words level: {level}")
        
        # Clear cache to ensure fresh data
        get_cached_learned_words.cache_clear()
        get_learned_words_cached.cache_clear()
        
        # Create keyboard
        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=get_text('back', user_id), callback_data="learned_words")],
            [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
        ])
        
        # Get learned words using fresh data from database
        learned_words = get_learned_words(user_id)
        level_words = learned_words.get(level, [])
        
        if not level_words:
            # Send new message for no words case
            await callback.message.answer(
                f"{get_text('no_words', user_id).format(level)}",
                reply_markup=keyboard
            )
            # Delete previous message with image
            await callback.message.delete()
            return
            
        # Create message with learned words for selected level
        message = f"{get_text('learned_words_level', user_id).format(level)}\n\n"
        
        # Calculate progress
        total_words = len(get_words_by_level_cached(level))
        progress = round((len(level_words) / total_words * 100), 1) if total_words > 0 else 0
        
        # Add progress information
        message += f"📊 {get_text('progress_label', user_id)}: {progress}%\n"
        message += f"✅ {get_text('words_learned', user_id)}: {len(level_words)}/{total_words}\n\n"
        
        # Add learned words list
        for word in level_words:
            message += f"✅ {word}\n"
            
        # Send new message instead of editing
        await callback.message.answer(
            message,
            reply_markup=keyboard
        )
        # Delete previous message with image
        await callback.message.delete()
        
        logger.info(f"Learned words shown for level {level} to user {user_id}")
    except Exception as e:
        logger.error(f"Error showing learned words for level {level} to user {user_id}: {e}")
        await callback.answer("❌ Error showing learned words", show_alert=True)

@router.callback_query(F.data == "return_to_main")
async def process_return_to_main(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle return to main menu request."""
    user_id = callback.from_user.id
    logger.info(f"User {user_id} returned to main menu")
    
    try:
        # Create keyboard
        keyboard = [
            [InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study")],
            [InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")],
            [InlineKeyboardButton(text=get_text('view_dictionary', user_id), callback_data="dictionary")],
            [InlineKeyboardButton(text=get_text('reset_progress', user_id), callback_data="reset_progress")]
        ]
        
        try:
            # Send image with menu
            photo = FSInputFile("images/choose_option.png")
            new_message = await callback.message.answer_photo(
                photo=photo,
                caption=get_text('welcome_message', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            # Delete old message
            await callback.message.delete()
            
            await state.set_state(LearningStates.choosing_option)
            logger.info(f"Main menu with image shown to user {user_id}")
            
        except Exception as e:
            logger.error(f"Error sending menu image to user {user_id}: {e}")
            # Fallback to text-only menu
            await callback.message.answer(
                get_text('welcome_message', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            await callback.message.delete()
            
    except Exception as e:
        logger.error(f"Error showing main menu to user {user_id}: {e}")
        await callback.answer("❌ Error showing main menu", show_alert=True)

@router.callback_query(F.data.startswith("next_"))
async def process_next_word(callback: CallbackQuery, state: FSMContext) -> None:
    """Handle next word request."""
    user_id = callback.from_user.id
    _, level = callback.data.split('_', 1)
    logger.info(f"User {user_id} requested next word for level: {level}")
    
    try:
        word = get_next_word(level, user_id)
        if word:
            # Calculate progress
            progress = calculate_progress(user_id, level)
            
            # Check if this is the last word in the level
            words = get_words_by_level_cached(level)
            learned_words = get_learned_words(user_id)
            level_words = learned_words.get(level, [])
            remaining_words = [w['word'] for w in words if w['word'] not in level_words]
            
            # If this is the last word, show a notification
            if len(remaining_words) == 1:
                await callback.answer(
                    get_text('last_word_warning', user_id),
                    show_alert=True
                )
            
            # Create keyboard
            keyboard = [
                [InlineKeyboardButton(
                    text=get_text('show_translation', user_id),
                    callback_data=f"translate_{level}_{word['word']}"
                )],
                [InlineKeyboardButton(
                    text=get_text('mark_learned', user_id),
                    callback_data=f"learned_{level}_{word['word']}"
                )],
                [InlineKeyboardButton(
                    text=get_text('next_word', user_id),
                    callback_data=f"next_{level}"
                )],
                [InlineKeyboardButton(
                    text=get_text('return', user_id),
                    callback_data="study"
                )]
            ]
            
            text = (
                f"📝 {get_text('word_label', user_id)}: {word['word']}\n"
                f"🔊 {get_text('transcription_label', user_id)}: {word['transcription']}\n"
                f"📋 {get_text('example_label', user_id)}: {word['example']}\n"
                f"📊 {get_text('progress_label', user_id)}: {progress}%"
            )
            
            try:
                await callback.message.edit_text(
                    text,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
                )
            except Exception as e:
                if "message is not modified" in str(e):
                    # Ignore the error if the message is not modified
                    raise e
                    
            await state.set_state(LearningStates.studying_words)
            logger.info(f"Next word shown to user {user_id}: {word['word']}")
        else:
            # Calculate final progress
            progress = calculate_progress(user_id, level)
            
            # Translate completion message dynamically
            completion_message = get_text('completion_message', user_id).format(level=level, progress=progress)
            
            try:
                # Send completion image with message
                photo = FSInputFile("images/certificate.png")
                await callback.message.answer_photo(
                    photo=photo,
                    caption=completion_message,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study")],
                        [InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")],
                        [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
                    ])
                )
                # Delete the previous message
                await callback.message.delete()
                await state.clear()
                logger.info(f"Completion message with certificate shown to user {user_id}")
                
            except Exception as e:
                logger.error(f"Error sending certificate image to user {user_id}: {e}")
                # Fallback to text-only completion message
                await callback.message.answer(
                    completion_message,
                    reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                        [InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study")],
                        [InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")],
                        [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
                    ])
                )
                await callback.message.delete()
    except Exception as e:
        logger.error(f"Error processing next word request for user {user_id}: {e}")

@router.callback_query(F.data.startswith("learned_level:"))
async def show_learned_words(callback: CallbackQuery):
    """Show learned words for selected level."""
    try:
        level = callback.data.split(":")[1]
        logger.info(f"User {callback.from_user.id} selected learned words level: {level}")
        
        # Get learned words for the user
        learned_words = get_learned_words(callback.from_user.id)
        
        # Get words for selected level
        level_words = learned_words.get(level, [])
        
        if not level_words:
            await callback.message.edit_text(
                f"{get_text('no_words', callback.from_user.id).format(level)}",
                reply_markup=create_learned_words_keyboard(callback.from_user.id)
            )
            return
            
        # Create message with learned words
        message = get_text('learned_words_level', callback.from_user.id).format(level) + "\n\n"
        for word in level_words:
            message += f"• {word}\n"
            
        await callback.message.edit_text(
            message,
            reply_markup=create_learned_words_keyboard(callback.from_user.id)
        )
        
    except Exception as e:
        logger.error(f"Error showing learned words: {e}")
        await callback.message.edit_text(
            "Произошла ошибка при отображении выученных слов.",
            reply_markup=create_learned_words_keyboard(callback.from_user.id)
        )

async def show_word_card(message: Message, word_data: Dict[str, str], level: str) -> None:
    """Show word card with options."""
    try:
        # Create keyboard
        keyboard = [
            [InlineKeyboardButton(
                text=get_text('mark_learned', message.from_user.id),
                callback_data=f"learned_{level}_{word_data['word']}"
            )],
            [InlineKeyboardButton(
                text=get_text('next_word', message.from_user.id),
                callback_data=f"next_{level}"
            )],
            [InlineKeyboardButton(
                text=get_text('return', message.from_user.id),
                callback_data="study"
            )]
        ]
        
        text = (
            f"📝 {get_text('word_label', message.from_user.id)}: {word_data['word']}\n"
            f"🔊 {get_text('transcription_label', message.from_user.id)}: {word_data['transcription']}\n"
            f"🔄 Translation: {word_data['translation']}\n"
            f"📋 {get_text('example_label', message.from_user.id)}: {word_data['example']}\n"
            f"🔄 Example translation: {word_data.get('example_translation', 'Translation not available')}\n\n"
        )
        
        await message.edit_text(
            text,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
        )
    except Exception as e:
        logger.error(f"Error showing word card: {e}")
        await message.edit_text("Error showing word card. Please try again.")

def create_main_keyboard(user_id: int) -> InlineKeyboardMarkup:
    """Create main menu keyboard."""
    keyboard = [
        [
            InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study_words"),
            InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")
        ],
        [
            InlineKeyboardButton(text=get_text('cancel_progress', user_id), callback_data="cancel_progress")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)

def create_learned_words_keyboard(user_id: int) -> InlineKeyboardMarkup:
    """Create keyboard for navigating learned words."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=get_text('back', user_id), callback_data="learned_words")],
            [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
        ]
    )

@router.callback_query(F.data == "cancel_progress")
async def cancel_progress(callback: CallbackQuery):
    """Show confirmation page before resetting progress."""
    try:
        user_id = callback.from_user.id
        
        # Create confirmation keyboard
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="⚠️ Yes, Reset Everything", callback_data="confirm_cancel_progress")],
                [InlineKeyboardButton(text="❌ No, Keep My Progress", callback_data="return_to_main")]
            ]
        )
        
        await callback.message.edit_text(
            get_text('reset_warning', user_id),
            reply_markup=keyboard
        )
        
    except Exception as e:
        logger.error(f"Error showing reset progress confirmation: {e}")
        await callback.answer("❌ Error showing confirmation. Please try again.", show_alert=True)

@router.callback_query(F.data == "confirm_cancel_progress")
async def process_cancel_progress_confirmation(callback: CallbackQuery):
    """Handle the confirmation of progress reset."""
    try:
        user_id = callback.from_user.id
        
        if delete_learned_words(user_id):
            keyboard = [
                [InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study")],
                [InlineKeyboardButton(text=get_text('view_dictionary', user_id), callback_data="dictionary")],
                [InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")]
            ]
            
            await callback.message.edit_text(
                get_text('progress_reset_success', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            logger.info(f"Progress reset successful for user {user_id}")
        else:
            await callback.answer("❌ Failed to reset progress. Please try again.", show_alert=True)
            logger.error(f"Failed to reset progress for user {user_id}")
            
    except Exception as e:
        logger.error(f"Error processing progress reset confirmation: {e}")
        await callback.answer("❌ Error resetting progress. Please try again.", show_alert=True)

@router.message(Command("donate"))
async def cmd_donate(message: Message) -> None:
    """Handle the /donate command."""
    user_id = message.from_user.id
    logger.info(f"User {user_id} requested the donate page")
    
    try:
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=get_text('donate_button', user_id), url="https://boosty.to/YOUR_USERNAME/donate")],
                [InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]
            ]
        )
        
        await message.answer(
            get_text('donate_message', user_id),
            reply_markup=keyboard
        )
        logger.info(f"Donate page shown to user {user_id}")
    except Exception as e:
        logger.error(f"Error showing donate page to user {user_id}: {e}")
        await message.answer("Sorry, something went wrong. Please try again later.")

@router.callback_query(F.data == "reset_progress")
async def process_reset_progress(callback: CallbackQuery):
    """Show confirmation page before resetting progress."""
    try:
        user_id = callback.from_user.id
        logger.info(f"User {user_id} requested to reset progress")
        
        # Create confirmation keyboard
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="⚠️ Yes, Reset Everything", callback_data="confirm_reset_progress")],
                [InlineKeyboardButton(text="❌ No, Keep My Progress", callback_data="return_to_main")]
            ]
        )
        
        # Send new message instead of editing
        await callback.message.answer(
            get_text('reset_warning', user_id),
            reply_markup=keyboard
        )
        # Delete the previous message with image
        await callback.message.delete()
        
    except Exception as e:
        logger.error(f"Error showing reset progress confirmation: {e}")
        await callback.answer("❌ Error showing confirmation. Please try again.", show_alert=True)

@router.callback_query(F.data == "confirm_reset_progress")
async def process_reset_progress_confirmation(callback: CallbackQuery):
    """Handle the confirmation of progress reset."""
    try:
        user_id = callback.from_user.id
        logger.info(f"User {user_id} confirmed progress reset")
        
        if delete_learned_words(user_id):
            # Clear caches to ensure fresh data
            get_cached_learned_words.cache_clear()
            get_learned_words_cached.cache_clear()
            
            keyboard = [
                [InlineKeyboardButton(text=get_text('study_words', user_id), callback_data="study")],
                [InlineKeyboardButton(text=get_text('learned_words', user_id), callback_data="learned_words")],
                [InlineKeyboardButton(text=get_text('view_dictionary', user_id), callback_data="dictionary")],
                [InlineKeyboardButton(text=get_text('reset_progress', user_id), callback_data="reset_progress")]
            ]
            
            await callback.message.edit_text(
                get_text('progress_reset_success', user_id),
                reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
            )
            logger.info(f"Progress reset successful for user {user_id}")
        else:
            await callback.answer("❌ Failed to reset progress. Please try again.", show_alert=True)
            logger.error(f"Failed to reset progress for user {user_id}")
            
    except Exception as e:
        logger.error(f"Error processing progress reset confirmation: {e}")
        await callback.answer("❌ Error resetting progress. Please try again.", show_alert=True)

@router.message(Command("links"))
async def cmd_links(message: Message) -> None:
    """Handle the /links command: show other bots and channels."""
    user_id = message.from_user.id
    logger.info(f"User {user_id} requested the links page")
    try:
        # List of your related bots/channels (replace with your own)
        links = [
            ("Your Bot Name", "https://t.me/your_bot_username"),
            # Add more links here
        ]
        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=name, url=url)] for name, url in links
            ] + [[InlineKeyboardButton(text=get_text('return_to_menu', user_id), callback_data="return_to_main")]]
        )
        await message.answer(
            get_text('links_title', user_id),
            reply_markup=keyboard,
            parse_mode="HTML"
        )
        logger.info(f"Links page shown to user {user_id}")
    except Exception as e:
        logger.error(f"Error showing links page to user {user_id}: {e}")
        await message.answer("Извините, не удалось показать список ссылок.")

# Add these constants at the top of the file after imports
LOCK_FILE = os.path.join(os.path.dirname(__file__), "bot.lock")
PID_FILE = os.path.join(os.path.dirname(__file__), "bot.pid")

def cleanup_files():
    """Clean up lock and pid files."""
    try:
        if os.path.exists(LOCK_FILE):
            os.remove(LOCK_FILE)
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
    except Exception as e:
        logger.error(f"Error cleaning up files: {e}")

def kill_existing_process():
    """Kill any existing bot process."""
    try:
        if os.path.exists(PID_FILE):
            with open(PID_FILE, 'r') as f:
                old_pid = int(f.read().strip())
            try:
                process = psutil.Process(old_pid)
                if process.name().startswith('python'):  # Verify it's a Python process
                    process.terminate()
                    process.wait(timeout=3)
                    logger.info(f"Terminated existing bot process (PID: {old_pid})")
            except (psutil.NoSuchProcess, psutil.TimeoutExpired):
                pass
    except Exception as e:
        logger.error(f"Error killing existing process: {e}")

def write_pid():
    """Write current process ID to file."""
    try:
        with open(PID_FILE, 'w') as f:
            f.write(str(os.getpid()))
    except Exception as e:
        logger.error(f"Error writing PID file: {e}")

def signal_handler(signum, frame):
    """Handle termination signals."""
    logger.info("Received termination signal")
    cleanup_files()
    sys.exit(0)

async def main() -> None:
    """Main function."""
    try:
        # Kill any existing bot process
        kill_existing_process()
        
        # Write current PID
        write_pid()
        
        # Register signal handlers
        signal.signal(signal.SIGINT, signal_handler)
        signal.signal(signal.SIGTERM, signal_handler)
        
        # Register cleanup on exit
        atexit.register(cleanup_files)
        
        # Use file lock to prevent multiple instances
        lock = FileLock(LOCK_FILE, timeout=1)
        try:
            with lock:
                # Initialize bot and dispatcher
                bot = Bot(token=TOKEN)
                dp = Dispatcher()
                
                # Register all handlers
                dp.include_router(router)
                
                # Start polling with proper shutdown
                logger.info("Starting bot...")
                try:
                    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
                finally:
                    await bot.session.close()
                    logger.info("Bot session closed")
                    
        except TimeoutError:
            logger.error("Another instance of the bot is already running")
            sys.exit(1)
            
    except Exception as e:
        logger.error(f"Error starting bot: {e}")
        sys.exit(1)
    finally:
        cleanup_files()

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.error(f"Bot stopped due to error: {e}")
    finally:
        cleanup_files()
        logger.info("Bot stopped")
