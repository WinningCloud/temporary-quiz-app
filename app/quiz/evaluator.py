import logging
from typing import Dict, Any, List, Optional
from datetime import datetime

logger = logging.getLogger(__name__)

class QuizEvaluator:
    """Evaluates quiz attempts and provides detailed feedback"""
    
    def evaluate_attempt(self, quiz_attempt: Dict[str, Any], 
                        questions: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Evaluate a quiz attempt"""
        user_answers = quiz_attempt.get('answers', {})
        total_questions = len(questions)
        correct_count = 0
        detailed_results = []
        
        for question in questions:
            question_id = question['id']
            user_answer = user_answers.get(str(question_id))
            correct_answer = question['correct_answer']
            
            is_correct = self._check_answer(user_answer, correct_answer, question['question_type'])
            
            if is_correct:
                correct_count += 1
            
            detailed_results.append({
                'question_id': question_id,
                'question_text': question['question_text'],
                'user_answer': user_answer,
                'correct_answer': correct_answer,
                'is_correct': is_correct,
                'explanation': question.get('explanation'),
                'difficulty': question.get('difficulty', 'medium')
            })
        
        score = (correct_count / total_questions) * 100 if total_questions > 0 else 0
        
        return {
            'score': score,
            'total_questions': total_questions,
            'correct_answers': correct_count,
            'incorrect_answers': total_questions - correct_count,
            'percentage': round(score, 2),
            'detailed_results': detailed_results,
            'performance_analysis': self._analyze_performance(detailed_results)
        }
    
    def _check_answer(self, user_answer: str, correct_answer: str, 
                     question_type: str) -> bool:
        """Check if user answer is correct"""
        if not user_answer:
            return False
        
        if question_type == 'multiple_choice':
            return user_answer.strip().upper() == correct_answer.strip().upper()
        elif question_type in ['short_answer', 'true_false']:
            # Case-insensitive comparison for text answers
            return user_answer.strip().lower() == correct_answer.strip().lower()
        else:
            # For essay questions, need more sophisticated checking
            return self._check_essay_answer(user_answer, correct_answer)
    
    def _check_essay_answer(self, user_answer: str, correct_answer: str) -> bool:
        """Check essay answers (simplified version)"""
        # In production, this would use NLP for semantic similarity
        user_lower = user_answer.lower()
        correct_lower = correct_answer.lower()
        
        # Check for key terms from correct answer
        key_terms = set(correct_lower.split())
        user_terms = set(user_lower.split())
        
        overlapping_terms = key_terms.intersection(user_terms)
        similarity = len(overlapping_terms) / len(key_terms) if key_terms else 0
        
        return similarity >= 0.6  # 60% overlap
    
    def _analyze_performance(self, detailed_results: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Analyze performance across different dimensions"""
        if not detailed_results:
            return {}
        
        # Analyze by difficulty
        difficulty_analysis = {}
        for result in detailed_results:
            difficulty = result['difficulty']
            if difficulty not in difficulty_analysis:
                difficulty_analysis[difficulty] = {'total': 0, 'correct': 0}
            
            difficulty_analysis[difficulty]['total'] += 1
            if result['is_correct']:
                difficulty_analysis[difficulty]['correct'] += 1
        
        # Calculate accuracy by difficulty
        for diff, stats in difficulty_analysis.items():
            stats['accuracy'] = (stats['correct'] / stats['total'] * 100) if stats['total'] > 0 else 0
        
        # Identify weak areas
        incorrect_questions = [r for r in detailed_results if not r['is_correct']]
        weak_topics = []
        
        # In production, this would analyze topics from questions
        if incorrect_questions:
            # Sample weak area identification
            weak_topics = ["Concept application", "Detailed analysis"]
        
        return {
            'difficulty_analysis': difficulty_analysis,
            'weak_areas': weak_topics,
            'total_time': len(detailed_results) * 60,  # Assuming 1 minute per question
            'recommendations': self._generate_recommendations(difficulty_analysis)
        }
    
    def _generate_recommendations(self, difficulty_analysis: Dict[str, Any]) -> List[str]:
        """Generate study recommendations based on performance"""
        recommendations = []
        
        for difficulty, stats in difficulty_analysis.items():
            accuracy = stats.get('accuracy', 0)
            
            if difficulty == 'hard' and accuracy < 50:
                recommendations.append(
                    "Focus on understanding complex concepts and their applications"
                )
            elif difficulty == 'medium' and accuracy < 70:
                recommendations.append(
                    "Practice applying concepts in different contexts"
                )
            elif difficulty == 'easy' and accuracy < 90:
                recommendations.append(
                    "Review basic concepts and definitions"
                )
        
        if not recommendations:
            recommendations.append(
                "Excellent performance! Consider challenging yourself with advanced topics."
            )
        
        return recommendations
    
    def calculate_time_bonus(self, time_taken: int, total_questions: int) -> float:
        """Calculate time bonus for quick completion"""
        average_time_per_question = 60  # seconds
        expected_time = total_questions * average_time_per_question
        
        if time_taken < expected_time:
            time_saved = expected_time - time_taken
            bonus_percentage = min(time_saved / expected_time * 10, 10)  # Max 10% bonus
            return bonus_percentage
        
        return 0.0
    
    def generate_feedback_report(self, evaluation: Dict[str, Any]) -> Dict[str, Any]:
        """Generate comprehensive feedback report"""
        performance = evaluation['performance_analysis']
        
        return {
            'overall_score': evaluation['percentage'],
            'grade': self._calculate_grade(evaluation['percentage']),
            'strengths': self._identify_strengths(performance),
            'weaknesses': self._identify_weaknesses(performance),
            'improvement_suggestions': self._generate_improvement_suggestions(evaluation),
            'study_plan': self._create_study_plan(performance),
            'comparison_stats': {
                'class_average': 75.0,  # Placeholder
                'percentile': self._calculate_percentile(evaluation['percentage']),
                'ranking': 'Top 25%'  # Placeholder
            }
        }
    
    def _calculate_grade(self, percentage: float) -> str:
        """Calculate letter grade"""
        if percentage >= 90:
            return 'A'
        elif percentage >= 80:
            return 'B'
        elif percentage >= 70:
            return 'C'
        elif percentage >= 60:
            return 'D'
        else:
            return 'F'
    
    def _identify_strengths(self, performance: Dict[str, Any]) -> List[str]:
        """Identify student strengths"""
        strengths = []
        difficulty_analysis = performance.get('difficulty_analysis', {})
        
        for difficulty, stats in difficulty_analysis.items():
            accuracy = stats.get('accuracy', 0)
            if accuracy >= 80:
                strengths.append(f"Strong in {difficulty} level questions")
        
        return strengths or ["Good foundational knowledge"]
    
    def _identify_weaknesses(self, performance: Dict[str, Any]) -> List[str]:
        """Identify areas for improvement"""
        weaknesses = []
        difficulty_analysis = performance.get('difficulty_analysis', {})
        
        for difficulty, stats in difficulty_analysis.items():
            accuracy = stats.get('accuracy', 0)
            if accuracy < 60:
                weaknesses.append(f"Needs improvement in {difficulty} questions")
        
        return weaknesses or ["Minor conceptual clarifications needed"]
    
    def _generate_improvement_suggestions(self, evaluation: Dict[str, Any]) -> List[str]:
        """Generate specific improvement suggestions"""
        suggestions = []
        
        incorrect_questions = [r for r in evaluation['detailed_results'] if not r['is_correct']]
        
        if incorrect_questions:
            # Group by question type or topic
            suggestions.append("Review the explanations for incorrect answers")
            
            if len(incorrect_questions) > 3:
                suggestions.append("Consider practicing similar question patterns")
        
        return suggestions
    
    def _create_study_plan(self, performance: Dict[str, Any]) -> Dict[str, Any]:
        """Create personalized study plan"""
        weak_areas = performance.get('weak_areas', [])
        
        plan = {
            'daily_goal': "Complete 20 practice questions daily",
            'weekly_focus': weak_areas[0] if weak_areas else "General revision",
            'resources': [
                "Review uploaded documents",
                "Practice with generated quizzes",
                "Participate in discussion forums"
            ],
            'timeline': {
                'week_1': "Focus on foundational concepts",
                'week_2': "Practice application questions",
                'week_3': "Take comprehensive tests"
            }
        }
        
        return plan
    
    def _calculate_percentile(self, percentage: float) -> float:
        """Calculate percentile (simplified)"""
        # In production, this would compare with actual historical data
        if percentage >= 90:
            return 95.0
        elif percentage >= 80:
            return 80.0
        elif percentage >= 70:
            return 60.0
        elif percentage >= 60:
            return 40.0
        else:
            return 20.0