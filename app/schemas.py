from pydantic import BaseModel, EmailStr, Field, validator
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum

class UserRole(str, Enum):
    ADMIN = "admin"
    STUDENT = "student"
    TEACHER = "teacher"

class QuestionType(str, Enum):
    MULTIPLE_CHOICE = "multiple_choice"
    TRUE_FALSE = "true_false"
    SHORT_ANSWER = "short_answer"

class DifficultyLevel(str, Enum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"

# User Schemas
class UserBase(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=50)
    full_name: Optional[str] = None

class UserCreate(UserBase):
    password: str = Field(..., min_length=8)
    role: UserRole = UserRole.STUDENT

class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    password: Optional[str] = None

class UserResponse(UserBase):
    id: int
    role: UserRole
    is_active: bool
    created_at: datetime
    
    class Config:
        from_attributes = True

# Auth Schemas
class Token(BaseModel):
    access_token: str
    token_type: str
    user: UserResponse

class TokenData(BaseModel):
    username: Optional[str] = None
    role: Optional[UserRole] = None

# Document Schemas
class DocumentBase(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None

class DocumentCreate(DocumentBase):
    pass

class DocumentResponse(DocumentBase):
    id: int
    filename: str
    file_size: Optional[int]
    topics: Optional[List[str]]
    is_processed: bool
    processing_status: str
    uploaded_by_id: Optional[int]
    created_at: datetime
    
    class Config:
        from_attributes = True

# Question Schemas
class QuestionBase(BaseModel):
    question_text: str = Field(..., min_length=10, max_length=500)
    question_type: QuestionType = QuestionType.MULTIPLE_CHOICE
    options: Optional[Dict[str, str]] = None
    correct_answer: str
    explanation: Optional[str] = None
    difficulty: DifficultyLevel = DifficultyLevel.MEDIUM
    topics: Optional[List[str]] = None

class QuestionCreate(QuestionBase):
    source_document_id: Optional[int] = None

class QuestionResponse(QuestionBase):
    id: int
    source_document_id: Optional[int]
    is_verified: bool
    created_at: datetime
    
    class Config:
        from_attributes = True

# Quiz Schemas
class QuizBase(BaseModel):
    title: str = Field(..., min_length=5, max_length=200)
    description: Optional[str] = None
    topics: List[str]
    duration_minutes: int = Field(30, ge=5, le=180)

class QuizCreate(QuizBase):
    question_ids: List[int]

class QuizResponse(QuizBase):
    id: int
    is_published: bool
    created_by_id: int
    created_at: datetime
    questions: List[QuestionResponse]
    
    class Config:
        from_attributes = True

class QuizAttemptCreate(BaseModel):
    answers: Dict[int, str]  # question_id: answer

class QuizAttemptResponse(BaseModel):
    id: int
    quiz_id: int
    user_id: int
    score: float
    total_questions: int
    correct_answers: int
    time_taken_seconds: int
    started_at: datetime
    completed_at: Optional[datetime]
    
    class Config:
        from_attributes = True

# RAG Schemas
class RAGQuery(BaseModel):
    query: str = Field(..., min_length=5, max_length=500)
    top_k: int = Field(5, ge=1, le=20)

class RAGResponse(BaseModel):
    results: List[Dict[str, Any]]
    query: str
    processing_time: float

# Topic Schemas
class TopicBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    description: Optional[str] = None

class TopicResponse(TopicBase):
    id: int
    created_at: datetime
    document_count: int = 0
    
    class Config:
        from_attributes = True