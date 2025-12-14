from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional
import random

from ..database import get_db
from ..auth import get_current_active_user
from .. import models, schemas
from ..quiz.services import QuizService
from ..documents.rag_engine import RAGEngine
from config import settings

router = APIRouter(prefix="/api/quiz", tags=["quiz"])

quiz_service = QuizService()
rag_engine = RAGEngine()

@router.post("/generate-from-documents")
async def generate_quiz_from_documents(
    document_ids: List[int],
    title: str,
    num_questions: int = 10,
    difficulty: Optional[str] = None,
    topics: Optional[List[str]] = None,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Generate a quiz from multiple documents"""
    if not document_ids:
        raise HTTPException(status_code=400, detail="No documents specified")
    
    # Get questions from specified documents
    query = db.query(models.Question)\
        .filter(models.Question.source_document_id.in_(document_ids))
    
    if difficulty:
        query = query.filter(models.Question.difficulty == difficulty)
    
    if topics:
        # Filter by topics (assuming topics is a JSON field)
        for topic in topics:
            query = query.filter(models.Question.topics.contains([topic]))
    
    all_questions = query.all()
    
    if len(all_questions) < num_questions:
        raise HTTPException(
            status_code=400,
            detail=f"Only {len(all_questions)} questions available. Requested {num_questions}."
        )
    
    # Select random questions
    selected_questions = random.sample(all_questions, min(num_questions, len(all_questions)))
    
    # Extract topics from selected questions
    quiz_topics = set()
    for question in selected_questions:
        if question.topics:
            quiz_topics.update(question.topics)
    
    # Create quiz
    quiz = models.Quiz(
        title=title,
        description=f"Generated from {len(document_ids)} document(s)",
        topics=list(quiz_topics),
        duration_minutes=settings.QUIZ_TIME_LIMIT_MINUTES,
        is_published=True,
        created_by_id=current_user.id
    )
    db.add(quiz)
    db.commit()
    db.refresh(quiz)
    
    # Add questions to quiz
    for i, question in enumerate(selected_questions):
        quiz_question = models.QuizQuestion(
            quiz_id=quiz.id,
            question_id=question.id,
            order=i,
            points=1
        )
        db.add(quiz_question)
    
    db.commit()
    
    return {
        "quiz_id": quiz.id,
        "title": quiz.title,
        "question_count": len(selected_questions),
        "topics": list(quiz_topics),
        "message": "Quiz generated successfully"
    }

@router.get("/recommendations")
async def get_quiz_recommendations(
    based_on: Optional[str] = None,  # 'performance', 'topics', 'recent'
    limit: int = 5,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get personalized quiz recommendations"""
    if based_on == 'performance':
        # Recommend based on weak areas
        attempts = db.query(models.QuizAttempt)\
            .filter(
                models.QuizAttempt.user_id == current_user.id,
                models.QuizAttempt.completed_at.isnot(None)
            )\
            .order_by(models.QuizAttempt.started_at.desc())\
            .limit(10)\
            .all()
        
        if not attempts:
            based_on = 'topics'  # Fallback if no attempts
        
        # Analyze weak topics (simplified)
        weak_topics = set()
        for attempt in attempts:
            if attempt.score < 70:  # Consider scores below 70% as weak
                quiz = db.query(models.Quiz).filter(models.Quiz.id == attempt.quiz_id).first()
                if quiz and quiz.topics:
                    weak_topics.update(quiz.topics)
        
        # Find quizzes focusing on weak topics
        if weak_topics:
            recommendations = []
            for topic in list(weak_topics)[:3]:  # Top 3 weak topics
                quizzes = db.query(models.Quiz)\
                    .filter(
                        models.Quiz.is_published == True,
                        models.Quiz.topics.contains([topic])
                    )\
                    .limit(2)\
                    .all()
                recommendations.extend(quizzes)
            
            # Remove duplicates
            seen_ids = set()
            unique_recommendations = []
            for quiz in recommendations:
                if quiz.id not in seen_ids:
                    seen_ids.add(quiz.id)
                    unique_recommendations.append(quiz)
            
            return unique_recommendations[:limit]
    
    if based_on == 'topics' or not based_on:
        # Recommend based on popular topics
        from sqlalchemy import func
        
        # Get user's attempted topics
        user_attempts = db.query(models.QuizAttempt)\
            .filter(models.QuizAttempt.user_id == current_user.id)\
            .all()
        
        attempted_quiz_ids = {attempt.quiz_id for attempt in user_attempts}
        
        # Find quizzes with new topics
        all_quizzes = db.query(models.Quiz)\
            .filter(
                models.Quiz.is_published == True,
                models.Quiz.id.notin_(attempted_quiz_ids)
            )\
            .order_by(func.random())\
            .limit(limit * 2)\
            .all()
        
        # Prioritize quizzes with many questions
        all_quizzes.sort(key=lambda q: len(q.questions_rel), reverse=True)
        
        return all_quizzes[:limit]
    
    # Default: recent quizzes
    recent_quizzes = db.query(models.Quiz)\
        .filter(models.Quiz.is_published == True)\
        .order_by(models.Quiz.created_at.desc())\
        .limit(limit)\
        .all()
    
    return recent_quizzes

@router.post("/rag/search")
async def rag_search(
    query: schemas.RAGQuery,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Search documents using RAG"""
    import time
    start_time = time.time()
    
    results = rag_engine.search(query.query, top_k=query.top_k)
    
    processing_time = time.time() - start_time
    
    return schemas.RAGResponse(
        results=results,
        query=query.query,
        processing_time=round(processing_time, 3)
    )

@router.get("/leaderboard")
async def get_leaderboard(
    quiz_id: Optional[int] = None,
    timeframe: str = "all_time",  # 'daily', 'weekly', 'monthly', 'all_time'
    limit: int = 20,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get leaderboard for quizzes"""
    from sqlalchemy import func
    import datetime
    
    query = db.query(
        models.User.username,
        models.User.full_name,
        func.count(models.QuizAttempt.id).label('attempts'),
        func.avg(models.QuizAttempt.score).label('average_score'),
        func.max(models.QuizAttempt.score).label('best_score')
    )\
        .join(models.QuizAttempt)\
        .filter(models.QuizAttempt.completed_at.isnot(None))
    
    if quiz_id:
        query = query.filter(models.QuizAttempt.quiz_id == quiz_id)
    
    # Apply timeframe filter
    now = datetime.datetime.now()
    if timeframe == 'daily':
        start_date = now - datetime.timedelta(days=1)
        query = query.filter(models.QuizAttempt.started_at >= start_date)
    elif timeframe == 'weekly':
        start_date = now - datetime.timedelta(weeks=1)
        query = query.filter(models.QuizAttempt.started_at >= start_date)
    elif timeframe == 'monthly':
        start_date = now - datetime.timedelta(days=30)
        query = query.filter(models.QuizAttempt.started_at >= start_date)
    
    leaderboard = query\
        .group_by(models.User.id)\
        .order_by(func.avg(models.QuizAttempt.score).desc())\
        .limit(limit)\
        .all()
    
    # Format response
    formatted = []
    for i, row in enumerate(leaderboard):
        formatted.append({
            "rank": i + 1,
            "username": row.username,
            "full_name": row.full_name,
            "attempts": row.attempts,
            "average_score": round(row.average_score, 2),
            "best_score": round(row.best_score, 2)
        })
    
    # Add current user's position if not in top
    current_user_data = None
    for entry in formatted:
        if entry["username"] == current_user.username:
            current_user_data = entry
            break
    
    if not current_user_data:
        # Calculate current user's stats
        user_query = db.query(
            func.count(models.QuizAttempt.id).label('attempts'),
            func.avg(models.QuizAttempt.score).label('average_score'),
            func.max(models.QuizAttempt.score).label('best_score')
        )\
            .filter(
                models.QuizAttempt.user_id == current_user.id,
                models.QuizAttempt.completed_at.isnot(None)
            )
        
        if quiz_id:
            user_query = user_query.filter(models.QuizAttempt.quiz_id == quiz_id)
        
        user_stats = user_query.first()
        
        if user_stats and user_stats.attempts > 0:
            current_user_data = {
                "rank": "> " + str(limit),
                "username": current_user.username,
                "full_name": current_user.full_name,
                "attempts": user_stats.attempts,
                "average_score": round(user_stats.average_score, 2),
                "best_score": round(user_stats.best_score, 2)
            }
    
    return {
        "leaderboard": formatted,
        "timeframe": timeframe,
        "current_user": current_user_data
    }

@router.get("/questions/random")
async def get_random_questions(
    count: int = 10,
    difficulty: Optional[str] = None,
    topic: Optional[str] = None,
    current_user: models.User = Depends(get_current_active_user),
    db: Session = Depends(get_db)
):
    """Get random practice questions"""
    query = db.query(models.Question).filter(models.Question.is_verified == True)
    
    if difficulty:
        query = query.filter(models.Question.difficulty == difficulty)
    
    if topic:
        query = query.filter(models.Question.topics.contains([topic]))
    
    all_questions = query.all()
    
    if count > len(all_questions):
        count = len(all_questions)
    
    selected = random.sample(all_questions, count)
    
    # Format response (hide correct answers for practice)
    formatted = []
    for question in selected:
        formatted.append({
            "id": question.id,
            "question_text": question.question_text,
            "question_type": question.question_type,
            "options": question.options,
            "difficulty": question.difficulty,
            "topics": question.topics,
            "explanation": None  # Don't show in practice mode
        })
    
    return {
        "questions": formatted,
        "count": len(formatted),
        "difficulty_distribution": self._get_difficulty_distribution(selected)
    }

def _get_difficulty_distribution(self, questions: List[models.Question]) -> Dict[str, int]:
    """Get difficulty distribution of questions"""
    distribution = {"easy": 0, "medium": 0, "hard": 0}
    for q in questions:
        if q.difficulty in distribution:
            distribution[q.difficulty] += 1
    return distribution