from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from datetime import datetime

from .. import models

class QuizService:
    """Service for quiz operations"""
    
    def create_quiz(self, db: Session, quiz_data: Dict[str, Any], user_id: int) -> models.Quiz:
        """Create a new quiz"""
        quiz = models.Quiz(
            title=quiz_data["title"],
            description=quiz_data.get("description"),
            topics=quiz_data.get("topics", []),
            duration_minutes=quiz_data.get("duration_minutes", 30),
            is_published=quiz_data.get("is_published", False),
            created_by_id=user_id
        )
        
        db.add(quiz)
        db.commit()
        db.refresh(quiz)
        
        # Add questions if provided
        question_ids = quiz_data.get("question_ids", [])
        if question_ids:
            self.add_questions_to_quiz(db, quiz.id, question_ids)
        
        return quiz
    
    def add_questions_to_quiz(self, db: Session, quiz_id: int, question_ids: List[int]):
        """Add questions to a quiz"""
        # Verify questions exist
        questions = db.query(models.Question)\
            .filter(models.Question.id.in_(question_ids))\
            .all()
        
        existing_ids = {q.id for q in questions}
        missing_ids = set(question_ids) - existing_ids
        
        if missing_ids:
            raise ValueError(f"Questions not found: {missing_ids}")
        
        # Remove existing quiz questions
        db.query(models.QuizQuestion)\
            .filter(models.QuizQuestion.quiz_id == quiz_id)\
            .delete()
        
        # Add new quiz questions
        for i, question_id in enumerate(question_ids):
            quiz_question = models.QuizQuestion(
                quiz_id=quiz_id,
                question_id=question_id,
                order=i,
                points=1
            )
            db.add(quiz_question)
        
        db.commit()
    
    def get_quiz_with_questions(self, db: Session, quiz_id: int, include_answers: bool = False):
        """Get quiz with its questions"""
        quiz = db.query(models.Quiz).filter(models.Quiz.id == quiz_id).first()
        if not quiz:
            return None
        
        quiz_questions = db.query(models.QuizQuestion)\
            .filter(models.QuizQuestion.quiz_id == quiz_id)\
            .order_by(models.QuizQuestion.order)\
            .all()
        
        question_ids = [qq.question_id for qq in quiz_questions]
        questions = db.query(models.Question)\
            .filter(models.Question.id.in_(question_ids))\
            .all()
        
        # Order questions as per quiz_questions
        question_dict = {q.id: q for q in questions}
        ordered_questions = []
        for qq in quiz_questions:
            question = question_dict.get(qq.question_id)
            if question:
                ordered_questions.append({
                    "id": question.id,
                    "question_text": question.question_text,
                    "question_type": question.question_type,
                    "options": question.options,
                    "correct_answer": question.correct_answer if include_answers else None,
                    "explanation": question.explanation if include_answers else None,
                    "difficulty": question.difficulty,
                    "topics": question.topics,
                    "points": qq.points,
                    "order": qq.order
                })
        
        return {
            "quiz": quiz,
            "questions": ordered_questions,
            "question_count": len(ordered_questions),
            "total_points": sum(qq.points for qq in quiz_questions)
        }
    
    def record_quiz_attempt(self, db: Session, attempt_data: Dict[str, Any]) -> models.QuizAttempt:
        """Record a quiz attempt"""
        attempt = models.QuizAttempt(
            quiz_id=attempt_data["quiz_id"],
            user_id=attempt_data["user_id"],
            score=attempt_data.get("score", 0),
            total_questions=attempt_data.get("total_questions", 0),
            correct_answers=attempt_data.get("correct_answers", 0),
            time_taken_seconds=attempt_data.get("time_taken_seconds", 0),
            answers=attempt_data.get("answers", {}),
            completed_at=datetime.now() if attempt_data.get("completed") else None
        )
        
        db.add(attempt)
        db.commit()
        db.refresh(attempt)
        
        return attempt
    
    def get_user_quiz_stats(self, db: Session, user_id: int) -> Dict[str, Any]:
        """Get user's quiz statistics"""
        attempts = db.query(models.QuizAttempt)\
            .filter(
                models.QuizAttempt.user_id == user_id,
                models.QuizAttempt.completed_at.isnot(None)
            )\
            .all()
        
        if not attempts:
            return {
                "total_attempts": 0,
                "average_score": 0,
                "best_score": 0,
                "total_time_minutes": 0,
                "improvement": 0
            }
        
        total_attempts = len(attempts)
        total_score = sum(a.score for a in attempts)
        average_score = total_score / total_attempts
        best_score = max(a.score for a in attempts)
        total_time_minutes = sum(a.time_taken_seconds for a in attempts) / 60
        
        # Calculate improvement (compare first 5 attempts with last 5)
        if total_attempts >= 10:
            first_five = attempts[:5]
            last_five = attempts[-5:]
            
            first_avg = sum(a.score for a in first_five) / 5
            last_avg = sum(a.score for a in last_five) / 5
            improvement = last_avg - first_avg
        else:
            improvement = 0
        
        return {
            "total_attempts": total_attempts,
            "average_score": round(average_score, 2),
            "best_score": round(best_score, 2),
            "total_time_minutes": round(total_time_minutes, 2),
            "improvement": round(improvement, 2)
        }