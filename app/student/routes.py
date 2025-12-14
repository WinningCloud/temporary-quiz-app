from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime

from ..database import get_db
from ..auth import get_current_student_user
from .. import models, schemas
from ..quiz.services import QuizService
from ..quiz.evaluator import QuizEvaluator
from config import settings

router = APIRouter(prefix="/api/student", tags=["student"])

quiz_service = QuizService()
quiz_evaluator = QuizEvaluator()

@router.get("/dashboard")
async def student_dashboard(
    current_user: models.User = Depends(get_current_student_user),
    db: Session = Depends(get_db)
):
    """Student dashboard"""
    # Get user's quiz attempts
    attempts = db.query(models.QuizAttempt)\
        .filter(models.QuizAttempt.user_id == current_user.id)\
        .order_by(models.QuizAttempt.started_at.desc())\
        .limit(10)\
        .all()
    
    # Calculate statistics
    total_attempts = db.query(models.QuizAttempt)\
        .filter(models.QuizAttempt.user_id == current_user.id)\
        .count()
    
    avg_score = db.query(models.QuizAttempt)\
        .filter(
            models.QuizAttempt.user_id == current_user.id,
            models.QuizAttempt.completed_at.isnot(None)
        )\
        .with_entities(models.QuizAttempt.score)\
        .all()
    
    avg_score = sum([s[0] for s in avg_score]) / len(avg_score) if avg_score else 0
    
    # Get available quizzes
    available_quizzes = db.query(models.Quiz)\
        .filter(models.Quiz.is_published == True)\
        .order_by(models.Quiz.created_at.desc())\
        .limit(5)\
        .all()
    
    # Get topics for recommendation
    all_topics = set()
    for quiz in available_quizzes:
        if quiz.topics:
            all_topics.update(quiz.topics)
    
    return {
        "user": {
            "username": current_user.username,
            "full_name": current_user.full_name,
            "email": current_user.email
        },
        "stats": {
            "total_attempts": total_attempts,
            "average_score": round(avg_score, 2),
            "last_activity": attempts[0].started_at if attempts else None
        },
        "recent_attempts": attempts,
        "available_quizzes": available_quizzes,
        "recommended_topics": list(all_topics)[:5]
    }

@router.get("/quizzes/available")
async def available_quizzes(
    skip: int = 0,
    limit: int = 20,
    topic: Optional[str] = None,
    difficulty: Optional[str] = None,
    current_user: models.User = Depends(get_current_student_user),
    db: Session = Depends(get_db)
):
    """Get available quizzes"""
    query = db.query(models.Quiz).filter(models.Quiz.is_published == True)
    
    if topic:
        query = query.filter(models.Quiz.topics.contains([topic]))
    
    quizzes = query.order_by(models.Quiz.created_at.desc())\
        .offset(skip)\
        .limit(limit)\
        .all()
    
    total = query.count()
    
    # Add question count to each quiz
    for quiz in quizzes:
        quiz.question_count = len(quiz.questions_rel)
    
    return {
        "quizzes": quizzes,
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.get("/quizzes/{quiz_id}")
async def get_quiz_details(
    quiz_id: int,
    current_user: models.User = Depends(get_current_student_user),
    db: Session = Depends(get_db)
):
    """Get quiz details with questions"""
    quiz = db.query(models.Quiz).filter(models.Quiz.id == quiz_id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found")
    
    if not quiz.is_published:
        raise HTTPException(status_code=403, detail="Quiz is not available")
    
    # Get questions for this quiz
    questions = db.query(models.Question)\
        .join(models.QuizQuestion)\
        .filter(models.QuizQuestion.quiz_id == quiz_id)\
        .order_by(models.QuizQuestion.order)\
        .all()
    
    # Format questions (hide correct answers)
    formatted_questions = []
    for q in questions:
        formatted_questions.append({
            "id": q.id,
            "question_text": q.question_text,
            "question_type": q.question_type,
            "options": q.options,
            "difficulty": q.difficulty,
            "explanation": None  # Don't show explanation before attempt
        })
    
    return {
        "quiz": {
            "id": quiz.id,
            "title": quiz.title,
            "description": quiz.description,
            "duration_minutes": quiz.duration_minutes,
            "topic_count": len(quiz.topics) if quiz.topics else 0
        },
        "questions": formatted_questions,
        "question_count": len(formatted_questions)
    }

@router.post("/quizzes/{quiz_id}/start")
async def start_quiz_attempt(
    quiz_id: int,
    current_user: models.User = Depends(get_current_student_user),
    db: Session = Depends(get_db)
):
    """Start a quiz attempt"""
    quiz = db.query(models.Quiz).filter(models.Quiz.id == quiz_id).first()
    if not quiz or not quiz.is_published:
        raise HTTPException(status_code=404, detail="Quiz not found")
    
    # Check for existing incomplete attempts
    existing_attempt = db.query(models.QuizAttempt)\
        .filter(
            models.QuizAttempt.quiz_id == quiz_id,
            models.QuizAttempt.user_id == current_user.id,
            models.QuizAttempt.completed_at.is_(None)
        )\
        .first()
    
    if existing_attempt:
        # Resume existing attempt
        return {
            "attempt_id": existing_attempt.id,
            "message": "Resuming existing attempt",
            "started_at": existing_attempt.started_at
        }
    
    # Create new attempt
    attempt = models.QuizAttempt(
        quiz_id=quiz_id,
        user_id=current_user.id,
        total_questions=len(quiz.questions_rel)
    )
    
    db.add(attempt)
    db.commit()
    db.refresh(attempt)
    
    return {
        "attempt_id": attempt.id,
        "message": "Quiz attempt started",
        "started_at": attempt.started_at,
        "time_limit_minutes": quiz.duration_minutes
    }

@router.post("/quizzes/attempts/{attempt_id}/submit")
async def submit_quiz_attempt(
    attempt_id: int,
    answers: schemas.QuizAttemptCreate,
    current_user: models.User = Depends(get_current_student_user),
    db: Session = Depends(get_db)
):
    """Submit quiz answers"""
    attempt = db.query(models.QuizAttempt)\
        .filter(
            models.QuizAttempt.id == attempt_id,
            models.QuizAttempt.user_id == current_user.id
        )\
        .first()
    
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    
    if attempt.completed_at:
        raise HTTPException(status_code=400, detail="Attempt already submitted")
    
    # Get quiz questions
    quiz_questions = db.query(models.QuizQuestion)\
        .filter(models.QuizQuestion.quiz_id == attempt.quiz_id)\
        .order_by(models.QuizQuestion.order)\
        .all()
    
    question_ids = [qq.question_id for qq in quiz_questions]
    questions = db.query(models.Question)\
        .filter(models.Question.id.in_(question_ids))\
        .all()
    
    question_dict = {q.id: q for q in questions}
    
    # Evaluate attempt
    evaluation = quiz_evaluator.evaluate_attempt(
        {"answers": answers.answers},
        [{
            "id": q.id,
            "question_text": q.question_text,
            "correct_answer": q.correct_answer,
            "question_type": q.question_type,
            "explanation": q.explanation,
            "difficulty": q.difficulty
        } for q in questions]
    )
    
    # Calculate time taken
    time_taken = (datetime.now() - attempt.started_at).total_seconds()
    
    # Update attempt
    attempt.score = evaluation['percentage']
    attempt.correct_answers = evaluation['correct_answers']
    attempt.time_taken_seconds = int(time_taken)
    attempt.answers = answers.answers
    attempt.completed_at = datetime.now()
    
    db.commit()
    
    # Generate feedback report
    feedback = quiz_evaluator.generate_feedback_report(evaluation)
    
    return {
        "attempt_id": attempt.id,
        "score": attempt.score,
        "correct_answers": attempt.correct_answers,
        "total_questions": attempt.total_questions,
        "time_taken_seconds": attempt.time_taken_seconds,
        "evaluation": evaluation,
        "feedback": feedback
    }

@router.get("/quizzes/attempts")
async def get_quiz_attempts(
    skip: int = 0,
    limit: int = 20,
    quiz_id: Optional[int] = None,
    current_user: models.User = Depends(get_current_student_user),
    db: Session = Depends(get_db)
):
    """Get user's quiz attempts"""
    query = db.query(models.QuizAttempt)\
        .filter(models.QuizAttempt.user_id == current_user.id)
    
    if quiz_id:
        query = query.filter(models.QuizAttempt.quiz_id == quiz_id)
    
    attempts = query.order_by(models.QuizAttempt.started_at.desc())\
        .offset(skip)\
        .limit(limit)\
        .all()
    
    total = query.count()
    
    # Add quiz details
    for attempt in attempts:
        quiz = db.query(models.Quiz).filter(models.Quiz.id == attempt.quiz_id).first()
        if quiz:
            attempt.quiz_title = quiz.title
    
    return {
        "attempts": attempts,
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.get("/quizzes/attempts/{attempt_id}")
async def get_attempt_details(
    attempt_id: int,
    current_user: models.User = Depends(get_current_student_user),
    db: Session = Depends(get_db)
):
    """Get detailed results for a quiz attempt"""
    attempt = db.query(models.QuizAttempt)\
        .filter(
            models.QuizAttempt.id == attempt_id,
            models.QuizAttempt.user_id == current_user.id
        )\
        .first()
    
    if not attempt:
        raise HTTPException(status_code=404, detail="Attempt not found")
    
    if not attempt.completed_at:
        raise HTTPException(status_code=400, detail="Attempt not completed")
    
    # Get quiz details
    quiz = db.query(models.Quiz).filter(models.Quiz.id == attempt.quiz_id).first()
    
    # Get questions and user answers
    quiz_questions = db.query(models.QuizQuestion)\
        .filter(models.QuizQuestion.quiz_id == attempt.quiz_id)\
        .order_by(models.QuizQuestion.order)\
        .all()
    
    question_ids = [qq.question_id for qq in quiz_questions]
    questions = db.query(models.Question)\
        .filter(models.Question.id.in_(question_ids))\
        .all()
    
    question_dict = {q.id: q for q in questions}
    
    # Format detailed results
    detailed_results = []
    for qq in quiz_questions:
        question = question_dict[qq.question_id]
        user_answer = attempt.answers.get(str(question.id))
        
        detailed_results.append({
            "question_id": question.id,
            "question_text": question.question_text,
            "question_type": question.question_type,
            "user_answer": user_answer,
            "correct_answer": question.correct_answer,
            "is_correct": user_answer == question.correct_answer,
            "explanation": question.explanation,
            "difficulty": question.difficulty,
            "options": question.options if question.question_type == "multiple_choice" else None
        })
    
    # Re-evaluate for consistent results
    evaluation = quiz_evaluator.evaluate_attempt(
        {"answers": attempt.answers},
        [{
            "id": q.id,
            "question_text": q.question_text,
            "correct_answer": q.correct_answer,
            "question_type": q.question_type,
            "explanation": q.explanation,
            "difficulty": q.difficulty
        } for q in questions]
    )
    
    feedback = quiz_evaluator.generate_feedback_report(evaluation)
    
    return {
        "attempt": {
            "id": attempt.id,
            "score": attempt.score,
            "correct_answers": attempt.correct_answers,
            "total_questions": attempt.total_questions,
            "time_taken_seconds": attempt.time_taken_seconds,
            "started_at": attempt.started_at,
            "completed_at": attempt.completed_at
        },
        "quiz": {
            "id": quiz.id,
            "title": quiz.title,
            "description": quiz.description,
            "topics": quiz.topics
        },
        "detailed_results": detailed_results,
        "evaluation": evaluation,
        "feedback": feedback
    }

@router.get("/topics")
async def get_topics(
    current_user: models.User = Depends(get_current_student_user),
    db: Session = Depends(get_db)
):
    """Get all topics with statistics"""
    # Get unique topics from quizzes
    quizzes = db.query(models.Quiz)\
        .filter(models.Quiz.is_published == True)\
        .all()
    
    topics = {}
    for quiz in quizzes:
        if quiz.topics:
            for topic in quiz.topics:
                if topic not in topics:
                    topics[topic] = 0
                topics[topic] += 1
    
    # Get user performance per topic
    user_attempts = db.query(models.QuizAttempt)\
        .filter(models.QuizAttempt.user_id == current_user.id)\
        .filter(models.QuizAttempt.completed_at.isnot(None))\
        .all()
    
    topic_performance = {}
    for attempt in user_attempts:
        quiz = db.query(models.Quiz).filter(models.Quiz.id == attempt.quiz_id).first()
        if quiz and quiz.topics:
            for topic in quiz.topics:
                if topic not in topic_performance:
                    topic_performance[topic] = {"attempts": 0, "total_score": 0}
                
                topic_performance[topic]["attempts"] += 1
                topic_performance[topic]["total_score"] += attempt.score
    
    # Calculate average scores
    for topic, stats in topic_performance.items():
        stats["average_score"] = stats["total_score"] / stats["attempts"] if stats["attempts"] > 0 else 0
    
    # Format response
    topic_list = []
    for topic, count in topics.items():
        performance = topic_performance.get(topic, {"attempts": 0, "average_score": 0})
        topic_list.append({
            "name": topic,
            "quiz_count": count,
            "user_attempts": performance["attempts"],
            "average_score": round(performance["average_score"], 2) if isinstance(performance.get("average_score"), (int, float)) else 0
        })
    
    # Sort by quiz count
    topic_list.sort(key=lambda x: x["quiz_count"], reverse=True)
    
    return {
        "topics": topic_list[:50],  # Limit to top 50
        "total_topics": len(topic_list)
    }

@router.get("/progress")
async def get_learning_progress(
    current_user: models.User = Depends(get_current_student_user),
    db: Session = Depends(get_db)
):
    """Get learning progress over time"""
    # Get all attempts with dates
    attempts = db.query(models.QuizAttempt)\
        .filter(
            models.QuizAttempt.user_id == current_user.id,
            models.QuizAttempt.completed_at.isnot(None)
        )\
        .order_by(models.QuizAttempt.started_at)\
        .all()
    
    # Group by date
    from collections import defaultdict
    import datetime
    
    daily_scores = defaultdict(list)
    
    for attempt in attempts:
        date = attempt.started_at.date()
        daily_scores[date].append(attempt.score)
    
    # Calculate daily averages
    progress_data = []
    for date, scores in sorted(daily_scores.items()):
        avg_score = sum(scores) / len(scores)
        progress_data.append({
            "date": date.isoformat(),
            "average_score": round(avg_score, 2),
            "attempt_count": len(scores)
        })
    
    # Calculate overall improvement
    if len(progress_data) >= 2:
        first_score = progress_data[0]["average_score"]
        last_score = progress_data[-1]["average_score"]
        improvement = last_score - first_score
    else:
        improvement = 0
    
    return {
        "progress_data": progress_data,
        "total_attempts": len(attempts),
        "overall_improvement": round(improvement, 2),
        "current_level": self._calculate_level(attempts[-1].score if attempts else 0)
    }
    
def _calculate_level(self, recent_score: float) -> str:
    """Calculate user level based on recent performance"""
    if recent_score >= 90:
        return "Expert"
    elif recent_score >= 75:
        return "Advanced"
    elif recent_score >= 60:
        return "Intermediate"
    else:
        return "Beginner"