import os
from typing import List
from pydantic import BaseSettings
from dotenv import load_dotenv

load_dotenv()

class Settings(BaseSettings):
    # App Settings
    APP_NAME: str = "QuizPro Platform"
    APP_VERSION: str = "1.0.0"
    DEBUG: bool = os.getenv("DEBUG", "False").lower() == "true"
    SECRET_KEY: str = os.getenv("SECRET_KEY", "your-secret-key-change-in-production")
    
    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./quiz_platform.db")
    
    # JWT
    JWT_SECRET: str = os.getenv("JWT_SECRET", "jwt-secret-key-change-this")
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days
    
    # File Upload
    UPLOAD_FOLDER: str = "uploads"
    MAX_CONTENT_LENGTH: int = 50 * 1024 * 1024  # 50MB
    ALLOWED_EXTENSIONS: List[str] = [".pdf", ".txt", ".docx", ".md"]
    
    # RAG Settings
    EMBEDDING_MODEL: str = "all-MiniLM-L6-v2"
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 200
    SIMILARITY_THRESHOLD: float = 0.7
    
    # Question Generation
    QUESTIONS_PER_PDF: int = 20
    MIN_QUESTION_LENGTH: int = 10
    MAX_QUESTION_LENGTH: int = 150
    
    # Quiz Settings
    DEFAULT_QUESTIONS_PER_QUIZ: int = 10
    QUIZ_TIME_LIMIT_MINUTES: int = 30
    
    class Config:
        env_file = ".env"

settings = Settings()