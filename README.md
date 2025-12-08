# LexiGo Bot - English Vocabulary Learning Telegram Bot

LexiGo Bot is an interactive Telegram bot designed to help users learn English vocabulary across different proficiency levels. The bot features a gamified learning experience with progress tracking, bilingual support (English/Russian), and an intuitive interface.

## 🌟 Features

### Core Functionality
- **Multi-level Learning**: Support for 5 English proficiency levels:
  - Beginner
  - Elementary  
  - Intermediate
  - Upper-Intermediate
  - Advanced

- **Interactive Word Cards**: Each word includes:
  - English word
  - Phonetic transcription
  - Translation
  - Example sentence with translation
  - Progress tracking

- **Progress Tracking**: 
  - Real-time progress calculation per level
  - Visual progress indicators
  - Learned words counter

- **Bilingual Interface**: 
  - Full support for English and Russian languages
  - Dynamic language switching via `/language` command

### User Interface Features
- **Study Mode**: Interactive word learning with show/hide translation
- **Dictionary View**: Browse all words by level
- **Learned Words**: Review previously learned vocabulary
- **Progress Reset**: Option to reset learning progress with confirmation

### Technical Features
- **Database Integration**: PostgreSQL with SQLAlchemy ORM
- **Caching System**: LRU cache for optimized performance
- **Error Handling**: Comprehensive logging and error recovery
- **Multi-instance Protection**: File locking to prevent duplicate processes
- **Docker Support**: Ready-to-deploy containerized setup

## 🚀 Quick Start

### Prerequisites
- Python 3.11+
- PostgreSQL database
- Telegram Bot Token (from @BotFather)

### Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/YOUR_USERNAME/lexigo-bot.git
   cd lexigo-bot
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables**
   
   Copy the example file and edit it:
   ```bash
   cp .env.example .env
   ```
   
   Edit `.env` and add your credentials:
   ```env
   TELEGRAM_BOT_TOKEN=YOUR_BOT_TOKEN_HERE
   ENV=PROD
   DATABASE_URL_PROD=postgresql://username:password@host:port/database_name
   ```

4. **Prepare vocabulary data**
   
   Create a `words.json` file with your vocabulary:
   ```bash
   cp words.example.json words.json
   ```
   
   Edit `words.json` with your vocabulary content (see structure below)

5. **Run the bot**
   ```bash
   python bot.py
   ```

## 🔧 Configuration

### Getting a Telegram Bot Token

1. Open Telegram and message [@BotFather](https://t.me/BotFather)
2. Send `/newbot` command
3. Follow the prompts to create your bot
4. Copy the provided token to your `.env` file

### Database Setup

#### Option 1: Railway PostgreSQL (Recommended for cloud deployment)
1. Create account at [Railway](https://railway.app)
2. Create new PostgreSQL database
3. Copy connection string to `DATABASE_URL_PROD` in your `.env` file

#### Option 2: Local PostgreSQL
1. Install PostgreSQL locally
2. Create database:
   ```bash
   createdb vocabulary_bot
   ```
3. Update connection string in `.env`:
   ```
   DATABASE_URL_PROD=postgresql://postgres:YOUR_PASSWORD@localhost:5432/vocabulary_bot
   ```

### Vocabulary Data Structure

Create a `words.json` file with the following structure:

```json
{
  "Beginner": [
    {
      "word": "hello",
      "transcription": "/həˈloʊ/",
      "translation": "привет",
      "example": "Hello, how are you?",
      "example_translation": "Привет, как дела?"
    }
  ],
  "Elementary": [],
  "Intermediate": [],
  "Upper-Intermediate": [],
  "Advanced": []
}
```

See `words.example.json` for a complete example.

## 🐳 Docker Deployment

### Using Docker Compose (Recommended)

1. **Create `docker-compose.yml`**:
   ```yaml
   version: '3.8'
   services:
     bot:
       build: .
       environment:
         - TELEGRAM_BOT_TOKEN=${TELEGRAM_BOT_TOKEN}
         - ENV=PROD
         - DATABASE_URL_PROD=${DATABASE_URL_PROD}
       volumes:
         - ./logs:/app/logs
       restart: unless-stopped
       depends_on:
         - db
     
     db:
       image: postgres:15
       environment:
         - POSTGRES_DB=vocabulary_bot
         - POSTGRES_USER=postgres
         - POSTGRES_PASSWORD=YOUR_PASSWORD_HERE
       volumes:
         - postgres_data:/var/lib/postgresql/data
       ports:
         - "5432:5432"
   
   volumes:
     postgres_data:
   ```

2. **Create `.env` file**:
   ```env
   TELEGRAM_BOT_TOKEN=YOUR_BOT_TOKEN_HERE
   DATABASE_URL_PROD=postgresql://postgres:YOUR_PASSWORD_HERE@db:5432/vocabulary_bot
   ```

3. **Deploy**:
   ```bash
   docker-compose up -d
   ```

### Using Docker Build

```bash
# Build image
docker build -t lexigo-bot .

# Run container
docker run -d \
  --name lexigo-bot \
  -e TELEGRAM_BOT_TOKEN=YOUR_TOKEN_HERE \
  -e ENV=PROD \
  -e DATABASE_URL_PROD=YOUR_DB_URL_HERE \
  lexigo-bot
```

## 🎯 Bot Commands

- `/start` - Start the bot and show welcome screen
- `/language` - Change interface language (English/Russian)
- `/donate` - Show donation information
- `/links` - Display useful related bots and channels
- `/stop` - Stop current learning session

## 📁 Project Structure

```
├── bot.py                    # Main bot application
├── database.py              # Database operations
├── models.py                # Database models
├── config/
│   └── logging_config.py    # Logging configuration
├── requirements.txt         # Python dependencies
├── Dockerfile              # Container configuration
├── .env.example            # Environment variables template
├── words.example.json      # Vocabulary data example
└── README.md               # This file
```

## 🖼️ Images (Optional)

The bot can display images for better UX. Create an `images/` directory with:
- `girl.jpg` - Welcome screen image
- `words_learning.png` - Study mode image
- `dictionary.png` - Dictionary mode image
- `progress.png` - Progress/learned words image
- `certificate.png` - Completion certificate image
- `choose_option.png` - Main menu image

**Note**: The bot works without images (text-only fallback).

## 🐛 Troubleshooting

### Common Issues

**Bot doesn't respond**:
- Verify bot token is correct
- Check network connectivity
- Review logs in `bot.log`

**Database connection errors**:
- Verify `DATABASE_URL_PROD` format is correct
- Ensure database server is running
- Check credentials are valid

**Words not loading**:
- Ensure `words.json` exists in project root
- Verify JSON structure is correct
- Check bot logs for import errors

## 📝 License

This project is open source. Feel free to use, modify, and distribute according to your needs.

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughly
5. Submit a pull request

## 💡 Customization Ideas

- Add more languages
- Implement spaced repetition algorithms
- Add audio pronunciation
- Create word categories/themes
- Add achievement system
- Implement word usage statistics

---

**Happy Learning! 📚🚀**