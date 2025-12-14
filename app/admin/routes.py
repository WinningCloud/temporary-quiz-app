from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Form, BackgroundTasks
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from typing import List, Optional
import os
import shutil
from pathlib import Path

from ..database import get_db
from ..auth import get_current_admin_user
from .. import models, schemas
from ..documents.services import DocumentService
from ..quiz.services import QuizService
from ..documents.processor import DocumentProcessor
from ..quiz.generator import QuestionGenerator
from config import settings

router = APIRouter(prefix="/api/admin", tags=["admin"])

document_service = DocumentService()
quiz_service = QuizService()
processor = DocumentProcessor()
question_generator = QuestionGenerator()

@router.get("/dashboard")
async def admin_dashboard(
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Admin dashboard statistics"""
    # Get counts
    total_users = db.query(models.User).count()
    total_students = db.query(models.User).filter(models.User.role == schemas.UserRole.STUDENT).count()
    total_documents = db.query(models.Document).count()
    total_questions = db.query(models.Question).count()
    total_quizzes = db.query(models.Quiz).count()
    total_attempts = db.query(models.QuizAttempt).count()
    
    # Recent activity
    recent_documents = db.query(models.Document).order_by(models.Document.created_at.desc()).limit(5).all()
    recent_quizzes = db.query(models.Quiz).order_by(models.Quiz.created_at.desc()).limit(5).all()
    
    return {
        "stats": {
            "total_users": total_users,
            "total_students": total_students,
            "total_documents": total_documents,
            "total_questions": total_questions,
            "total_quizzes": total_quizzes,
            "total_attempts": total_attempts
        },
        "recent_documents": recent_documents,
        "recent_quizzes": recent_quizzes
    }

@router.post("/documents/upload")
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    title: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Upload and process document"""
    # Validate file
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file provided")
    
    # Check file extension
    file_ext = Path(file.filename).suffix.lower()
    if file_ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"File type not allowed. Allowed types: {', '.join(settings.ALLOWED_EXTENSIONS)}"
        )
    
    # Create upload directory
    upload_dir = Path(settings.UPLOAD_FOLDER)
    upload_dir.mkdir(exist_ok=True)
    
    # Generate unique filename
    unique_filename = f"{current_user.id}_{int(os.urandom(4).hex(), 16)}_{file.filename}"
    filepath = upload_dir / unique_filename
    
    try:
        # Save file
        with open(filepath, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        # Create document record
        document = models.Document(
            filename=file.filename,
            filepath=str(filepath),
            file_size=filepath.stat().st_size,
            title=title or file.filename,
            description=description,
            uploaded_by_id=current_user.id,
            processing_status="pending"
        )
        
        db.add(document)
        db.commit()
        db.refresh(document)
        
        # Process document in background
        background_tasks.add_task(
            process_document_background,
            document.id,
            str(filepath),
            db
        )
        
        return {
            "message": "Document uploaded successfully. Processing started.",
            "document_id": document.id,
            "filename": document.filename,
            "processing_status": document.processing_status
        }
        
    except Exception as e:
        # Clean up if error
        if filepath.exists():
            filepath.unlink()
        raise HTTPException(status_code=500, detail=f"Error uploading file: {str(e)}")

async def process_document_background(document_id: int, filepath: str, db: Session):
    """Background task to process document and generate questions"""
    try:
        # Get document
        document = db.query(models.Document).filter(models.Document.id == document_id).first()
        if not document:
            return
        
        # Update status
        document.processing_status = "processing"
        db.commit()
        
        # Extract text based on file type
        text = ""
        file_ext = Path(filepath).suffix.lower()
        
        if file_ext == ".pdf":
            text = processor.extract_text_from_pdf(filepath)
        elif file_ext == ".txt":
            text = processor.extract_text_from_txt(filepath)
        elif file_ext == ".docx":
            text = processor.extract_text_from_docx(filepath)
        elif file_ext == ".md":
            text = processor.extract_text_from_txt(filepath)
        
        if not text:
            document.processing_status = "failed"
            db.commit()
            return
        
        # Extract topics
        topics = processor.extract_topics(text)
        document.topics = topics
        
        # Generate questions
        questions = question_generator.generate_questions_from_document(
            text, 
            str(document_id)
        )
        
        # Save questions to database
        for q_data in questions:
            question = models.Question(
                question_text=q_data['question_text'],
                question_type=q_data['question_type'],
                options=q_data.get('options'),
                correct_answer=q_data['correct_answer'],
                explanation=q_data.get('explanation'),
                difficulty=q_data.get('difficulty', 'medium'),
                topics=q_data.get('topics', []),
                source_context=q_data.get('source_context', ''),
                source_document_id=document.id,
                is_verified=True,  # Admin-uploaded documents auto-verify
                verified_by_id=document.uploaded_by_id
            )
            db.add(question)
        
        # Update document status
        document.is_processed = True
        document.processing_status = "completed"
        db.commit()
        
        # Log success
        print(f"Document {document_id} processed successfully. Generated {len(questions)} questions.")
        
    except Exception as e:
        # Update status to failed
        document = db.query(models.Document).filter(models.Document.id == document_id).first()
        if document:
            document.processing_status = "failed"
            db.commit()
        print(f"Error processing document {document_id}: {str(e)}")

@router.get("/documents")
async def list_documents(
    skip: int = 0,
    limit: int = 50,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """List all documents"""
    documents = db.query(models.Document)\
        .order_by(models.Document.created_at.desc())\
        .offset(skip)\
        .limit(limit)\
        .all()
    
    total = db.query(models.Document).count()
    
    return {
        "documents": documents,
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.get("/documents/{document_id}")
async def get_document(
    document_id: int,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Get document details with questions"""
    document = db.query(models.Document).filter(models.Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    
    questions = db.query(models.Question)\
        .filter(models.Question.source_document_id == document_id)\
        .all()
    
    return {
        "document": document,
        "questions": questions,
        "question_count": len(questions)
    }

@router.post("/documents/{document_id}/reprocess")
async def reprocess_document(
    document_id: int,
    background_tasks: BackgroundTasks,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Reprocess document to generate new questions"""
    document = db.query(models.Document).filter(models.Document.id == document_id).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")
    
    # Delete existing questions
    db.query(models.Question)\
        .filter(models.Question.source_document_id == document_id)\
        .delete()
    
    # Reset document status
    document.is_processed = False
    document.processing_status = "pending"
    db.commit()
    
    # Reprocess in background
    background_tasks.add_task(
        process_document_background,
        document.id,
        document.filepath,
        db
    )
    
    return {"message": "Document reprocessing started"}

@router.get("/questions")
async def list_questions(
    skip: int = 0,
    limit: int = 50,
    verified: Optional[bool] = None,
    difficulty: Optional[str] = None,
    topic: Optional[str] = None,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """List all questions with filters"""
    query = db.query(models.Question)
    
    if verified is not None:
        query = query.filter(models.Question.is_verified == verified)
    
    if difficulty:
        query = query.filter(models.Question.difficulty == difficulty)
    
    if topic:
        query = query.filter(models.Question.topics.contains([topic]))
    
    questions = query.order_by(models.Question.created_at.desc())\
        .offset(skip)\
        .limit(limit)\
        .all()
    
    total = query.count()
    
    return {
        "questions": questions,
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.put("/questions/{question_id}/verify")
async def verify_question(
    question_id: int,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Verify a question"""
    question = db.query(models.Question).filter(models.Question.id == question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="Question not found")
    
    question.is_verified = True
    question.verified_by_id = current_user.id
    db.commit()
    
    return {"message": "Question verified successfully"}

@router.delete("/questions/{question_id}")
async def delete_question(
    question_id: int,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Delete a question"""
    question = db.query(models.Question).filter(models.Question.id == question_id).first()
    if not question:
        raise HTTPException(status_code=404, detail="Question not found")
    
    db.delete(question)
    db.commit()
    
    return {"message": "Question deleted successfully"}

@router.post("/quizzes")
async def create_quiz(
    quiz_data: schemas.QuizCreate,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Create a quiz"""
    # Verify questions exist
    questions = db.query(models.Question)\
        .filter(models.Question.id.in_(quiz_data.question_ids))\
        .all()
    
    if len(questions) != len(quiz_data.question_ids):
        raise HTTPException(status_code=400, detail="Some questions not found")
    
    # Create quiz
    quiz = models.Quiz(
        title=quiz_data.title,
        description=quiz_data.description,
        topics=quiz_data.topics,
        duration_minutes=quiz_data.duration_minutes,
        is_published=True,
        created_by_id=current_user.id
    )
    db.add(quiz)
    db.commit()
    db.refresh(quiz)
    
    # Add questions to quiz
    for i, question_id in enumerate(quiz_data.question_ids):
        quiz_question = models.QuizQuestion(
            quiz_id=quiz.id,
            question_id=question_id,
            order=i,
            points=1
        )
        db.add(quiz_question)
    
    db.commit()
    
    return quiz

@router.get("/quizzes")
async def list_quizzes(
    skip: int = 0,
    limit: int = 50,
    published: Optional[bool] = None,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """List all quizzes"""
    query = db.query(models.Quiz)
    
    if published is not None:
        query = query.filter(models.Quiz.is_published == published)
    
    quizzes = query.order_by(models.Quiz.created_at.desc())\
        .offset(skip)\
        .limit(limit)\
        .all()
    
    total = query.count()
    
    return {
        "quizzes": quizzes,
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.get("/users")
async def list_users(
    skip: int = 0,
    limit: int = 50,
    role: Optional[str] = None,
    active: Optional[bool] = None,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """List all users"""
    query = db.query(models.User)
    
    if role:
        query = query.filter(models.User.role == role)
    
    if active is not None:
        query = query.filter(models.User.is_active == active)
    
    users = query.order_by(models.User.created_at.desc())\
        .offset(skip)\
        .limit(limit)\
        .all()
    
    total = query.count()
    
    return {
        "users": users,
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.put("/users/{user_id}/status")
async def update_user_status(
    user_id: int,
    is_active: bool,
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Activate/deactivate user"""
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    
    user.is_active = is_active
    db.commit()
    
    return {"message": f"User {'activated' if is_active else 'deactivated'} successfully"}

@router.get("/analytics/overview")
async def analytics_overview(
    current_user: models.User = Depends(get_current_admin_user),
    db: Session = Depends(get_db)
):
    """Get platform analytics"""
    # User growth
    from sqlalchemy import func
    import datetime
    
    # Last 30 days data
    thirty_days_ago = datetime.datetime.now() - datetime.timedelta(days=30)
    
    new_users = db.query(models.User)\
        .filter(models.User.created_at >= thirty_days_ago)\
        .count()
    
    new_quizzes = db.query(models.Quiz)\
        .filter(models.Quiz.created_at >= thirty_days_ago)\
        .count()
    
    total_attempts = db.query(models.QuizAttempt)\
        .filter(models.QuizAttempt.started_at >= thirty_days_ago)\
        .count()
    
    # Average scores
    avg_score = db.query(func.avg(models.QuizAttempt.score))\
        .filter(models.QuizAttempt.completed_at.isnot(None))\
        .scalar() or 0
    
    # Topic popularity
    from sqlalchemy import text
    popular_topics = db.execute(text("""
        SELECT topic, COUNT(*) as count 
        FROM questions 
        WHERE topics IS NOT NULL 
        GROUP BY topic 
        ORDER BY count DESC 
        LIMIT 10
    """)).fetchall()
    
    return {
        "period": "last_30_days",
        "new_users": new_users,
        "new_quizzes": new_quizzes,
        "total_attempts": total_attempts,
        "average_score": round(float(avg_score), 2),
        "popular_topics": [{"topic": t[0], "count": t[1]} for t in popular_topics]
    }