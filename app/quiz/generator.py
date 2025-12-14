import re
import logging
import random
from typing import List, Dict, Any, Optional, Tuple
from enum import Enum

from app.documents.processor import DocumentProcessor
from app.documents.rag_engine import RAGEngine
from config import settings

logger = logging.getLogger(__name__)

class QuestionGenerator:
    """Advanced question generator with logical, meaningful questions"""
    
    def __init__(self):
        self.processor = DocumentProcessor()
        self.rag = RAGEngine()
        
        # Question templates for different types
        self.templates = {
            'definition': [
                "What is the definition of {concept}?",
                "How would you define {concept}?",
                "Which of the following best describes {concept}?"
            ],
            'application': [
                "How is {concept} applied in {context}?",
                "What is a practical example of {concept}?",
                "In which situation would you use {concept}?"
            ],
            'comparison': [
                "What is the difference between {concept1} and {concept2}?",
                "Compare and contrast {concept1} with {concept2}.",
                "How does {concept1} differ from {concept2}?"
            ],
            'cause_effect': [
                "What causes {effect}?",
                "What are the effects of {cause}?",
                "How does {factor} lead to {outcome}?"
            ],
            'process': [
                "What are the steps involved in {process}?",
                "Describe the process of {process}.",
                "How is {process} carried out?"
            ],
            'analysis': [
                "Analyze the relationship between {concept1} and {concept2}.",
                "What are the implications of {concept}?",
                "How does {factor} affect {outcome}?"
            ]
        }
        
        # Distractor generators for different domains
        self.distractor_patterns = {
            'science': ['common misconception', 'similar sounding term', 'related but different concept'],
            'math': ['common calculation error', 'misapplied formula', 'off-by-one error'],
            'history': ['chronologically close event', 'similar named entity', 'common confusion'],
            'literature': ['similar theme work', 'same author different work', 'common misinterpretation']
        }
    
    def generate_questions_from_document(self, document_text: str, document_id: str, 
                                         num_questions: int = None) -> List[Dict[str, Any]]:
        """Generate meaningful questions from document text"""
        if num_questions is None:
            num_questions = settings.QUESTIONS_PER_PDF
        
        # Process document
        chunks = self.processor.chunk_text(document_text)
        topics = self.processor.extract_topics(document_text)
        concepts = self.processor.extract_key_concepts(document_text)
        
        # Add to RAG for context retrieval
        embeddings = self.rag.create_embeddings(chunks)
        self.rag.add_document(document_id, chunks, embeddings, {
            'topics': topics,
            'concepts': concepts,
            'chunk_count': len(chunks)
        })
        
        # Generate questions
        questions = []
        generated_count = 0
        
        # Generate from key concepts
        for concept in concepts[:min(10, len(concepts))]:
            if generated_count >= num_questions:
                break
            
            # Get relevant context for this concept
            context_chunks = self.rag.retrieve_relevant_context(concept, max_chunks=2)
            if not context_chunks:
                continue
            
            # Generate question based on concept
            question_data = self._generate_question_from_concept(concept, context_chunks[0], topics)
            if question_data:
                question_data.update({
                    'source_document_id': document_id,
                    'source_context': context_chunks[0][:500]  # Store source context
                })
                questions.append(question_data)
                generated_count += 1
        
        # Generate from important topics
        for topic in topics[:min(10, len(topics))]:
            if generated_count >= num_questions:
                break
            
            context_chunks = self.rag.retrieve_relevant_context(topic, max_chunks=2)
            if not context_chunks:
                continue
            
            question_data = self._generate_question_from_topic(topic, context_chunks[0])
            if question_data:
                question_data.update({
                    'source_document_id': document_id,
                    'source_context': context_chunks[0][:500]
                })
                questions.append(question_data)
                generated_count += 1
        
        # Generate comparison questions between concepts
        if len(concepts) >= 2 and generated_count < num_questions:
            for i in range(min(len(concepts) - 1, 5)):
                if generated_count >= num_questions:
                    break
                
                concept1 = concepts[i]
                concept2 = concepts[i + 1]
                
                question_data = self._generate_comparison_question(concept1, concept2)
                if question_data:
                    question_data.update({
                        'source_document_id': document_id,
                        'topics': [concept1, concept2]
                    })
                    questions.append(question_data)
                    generated_count += 1
        
        return questions
    
    def _generate_question_from_concept(self, concept: str, context: str, 
                                       topics: List[str]) -> Optional[Dict[str, Any]]:
        """Generate a meaningful question about a concept"""
        try:
            # Determine question type based on context
            question_type = self._determine_question_type(context)
            template = random.choice(self.templates[question_type])
            
            if question_type == 'comparison':
                # Find another concept to compare with
                other_concepts = [t for t in topics if t != concept]
                if other_concepts:
                    other_concept = random.choice(other_concepts)
                    question_text = template.format(concept1=concept, concept2=other_concept)
                else:
                    question_text = template.format(concept=concept)
            else:
                question_text = template.format(concept=concept)
            
            # Generate options
            options, correct_answer = self._generate_options(concept, context, topics)
            
            # Generate explanation
            explanation = self._generate_explanation(concept, context)
            
            # Determine difficulty
            difficulty = self._determine_difficulty(concept, context)
            
            return {
                'question_text': question_text,
                'question_type': 'multiple_choice',
                'options': options,
                'correct_answer': correct_answer,
                'explanation': explanation,
                'difficulty': difficulty,
                'topics': [concept]
            }
            
        except Exception as e:
            logger.error(f"Error generating question for concept {concept}: {str(e)}")
            return None
    
    def _generate_question_from_topic(self, topic: str, context: str) -> Optional[Dict[str, Any]]:
        """Generate question from a topic"""
        try:
            # Extract key information from context
            sentences = self.processor._clean_text(context).split('. ')
            
            # Find a meaningful sentence about the topic
            relevant_sentences = [s for s in sentences if topic.lower() in s.lower()]
            if not relevant_sentences:
                return None
            
            base_sentence = relevant_sentences[0]
            
            # Create fill-in-the-blank or multiple choice
            if len(base_sentence.split()) > 8:
                # Create fill-in-the-blank
                words = base_sentence.split()
                blank_index = len(words) // 2
                correct_word = words[blank_index]
                
                # Ensure it's not a stopword
                while correct_word.lower() in self.processor.stop_words and blank_index < len(words) - 1:
                    blank_index += 1
                    correct_word = words[blank_index]
                
                question_words = words.copy()
                question_words[blank_index] = "______"
                question_text = f"Complete the sentence: {' '.join(question_words)}"
                
                # Generate options
                options = self._generate_fill_blank_options(correct_word, base_sentence)
                
                return {
                    'question_text': question_text,
                    'question_type': 'multiple_choice',
                    'options': options,
                    'correct_answer': 'A',  # First option is correct
                    'explanation': f"The complete sentence is: {base_sentence}",
                    'difficulty': 'medium',
                    'topics': [topic]
                }
            
        except Exception as e:
            logger.error(f"Error generating question for topic {topic}: {str(e)}")
        
        return None
    
    def _generate_comparison_question(self, concept1: str, concept2: str) -> Optional[Dict[str, Any]]:
        """Generate comparison question between two concepts"""
        try:
            template = random.choice(self.templates['comparison'])
            question_text = template.format(concept1=concept1, concept2=concept2)
            
            # Generate options based on relationship
            options = {
                'A': f"{concept1} is a subset of {concept2}",
                'B': f"{concept2} is a subset of {concept1}",
                'C': f"They are completely different concepts",
                'D': f"They are related but have distinct characteristics"
            }
            
            # For now, default to D (most neutral)
            correct_answer = 'D'
            
            explanation = f"{concept1} and {concept2} are related concepts in this context, " \
                         f"but they have distinct characteristics and applications."
            
            return {
                'question_text': question_text,
                'question_type': 'multiple_choice',
                'options': options,
                'correct_answer': correct_answer,
                'explanation': explanation,
                'difficulty': 'hard',
                'topics': [concept1, concept2]
            }
            
        except Exception as e:
            logger.error(f"Error generating comparison question: {str(e)}")
            return None
    
    def _determine_question_type(self, context: str) -> str:
        """Determine the most appropriate question type based on context"""
        context_lower = context.lower()
        
        if any(word in context_lower for word in ['defined as', 'definition', 'means', 'refers to']):
            return 'definition'
        elif any(word in context_lower for word in ['example', 'application', 'used in', 'applied']):
            return 'application'
        elif any(word in context_lower for word in ['difference', 'compared to', 'versus', 'unlike']):
            return 'comparison'
        elif any(word in context_lower for word in ['cause', 'effect', 'result', 'lead to']):
            return 'cause_effect'
        elif any(word in context_lower for word in ['process', 'steps', 'procedure', 'method']):
            return 'process'
        else:
            return 'analysis'
    
    def _generate_options(self, concept: str, context: str, topics: List[str]) -> Tuple[Dict[str, str], str]:
        """Generate meaningful options for multiple choice questions"""
        # Correct answer (simplified - in production, extract from context)
        correct_answer = self._extract_correct_answer(concept, context)
        
        # Generate distractors
        distractors = self._generate_distractors(concept, context, topics)
        
        # Combine and shuffle
        all_options = [correct_answer] + distractors[:3]  # Total 4 options
        random.shuffle(all_options)
        
        # Create options dictionary
        options = {}
        correct_key = None
        
        for i, option in enumerate(all_options):
            key = chr(65 + i)  # A, B, C, D
            options[key] = option
            if option == correct_answer:
                correct_key = key
        
        return options, correct_key
    
    def _generate_fill_blank_options(self, correct_word: str, context: str) -> Dict[str, str]:
        """Generate options for fill-in-the-blank questions"""
        # Extract potential distractors from context
        words = context.split()
        candidate_words = [w for w in words if w.lower() != correct_word.lower() and len(w) > 3]
        
        # Select distractors
        distractors = random.sample(candidate_words, min(3, len(candidate_words)))
        
        # Ensure all are unique
        all_words = [correct_word] + distractors
        all_words = list(dict.fromkeys(all_words))[:4]  # Remove duplicates
        
        # Shuffle
        random.shuffle(all_words)
        
        # Create options
        options = {}
        correct_key = None
        
        for i, word in enumerate(all_words[:4]):
            key = chr(65 + i)
            options[key] = word
            if word == correct_word:
                correct_key = key
        
        # If correct word not in options, add it
        if correct_key is None:
            options['A'] = correct_word
            correct_key = 'A'
            # Replace a random option
            replace_key = random.choice([k for k in options.keys() if k != 'A'])
            del options[replace_key]
        
        return options
    
    def _extract_correct_answer(self, concept: str, context: str) -> str:
        """Extract correct answer from context"""
        # Find sentences about the concept
        sentences = context.split('. ')
        for sentence in sentences:
            if concept.lower() in sentence.lower():
                # Try to extract definition or key point
                if 'is' in sentence or 'are' in sentence:
                    parts = sentence.split(' is ' if ' is ' in sentence else ' are ')
                    if len(parts) > 1:
                        return parts[1].strip('.,')
        
        # Fallback
        return f"A key concept related to {concept}"
    
    def _generate_distractors(self, concept: str, context: str, topics: List[str]) -> List[str]:
        """Generate meaningful distractors"""
        distractors = []
        
        # 1. Use other topics as distractors
        other_topics = [t for t in topics if t != concept]
        if other_topics:
            distractors.append(f"Related to {random.choice(other_topics)}")
        
        # 2. Common misconceptions
        common_misconceptions = [
            "A common misunderstanding of this concept",
            "An oversimplified version",
            "The opposite of the actual concept"
        ]
        distractors.append(random.choice(common_misconceptions))
        
        # 3. Related but incorrect
        if ' ' in concept:
            # For multi-word concepts, use parts
            words = concept.split()
            if len(words) > 1:
                distractors.append(f"Focuses only on {words[0]}")
                distractors.append(f"Focuses only on {words[-1]}")
        
        # 4. Generic distractors
        generic_distractors = [
            "Not directly related to this context",
            "A broader category that includes this",
            "A specific case of a more general principle"
        ]
        distractors.append(random.choice(generic_distractors))
        
        return list(set(distractors))[:3]  # Remove duplicates
    
    def _generate_explanation(self, concept: str, context: str) -> str:
        """Generate explanation for the answer"""
        # Extract relevant sentences
        sentences = context.split('. ')
        relevant = [s for s in sentences if concept.lower() in s.lower()]
        
        if relevant:
            explanation = relevant[0]
            if len(relevant) > 1:
                explanation += f" {relevant[1]}"
        else:
            explanation = f"This question tests understanding of {concept}, " \
                         f"which is a key concept in this context."
        
        return explanation
    
    def _determine_difficulty(self, concept: str, context: str) -> str:
        """Determine question difficulty"""
        # Simple heuristic based on concept complexity and context length
        concept_complexity = len(concept.split())
        context_complexity = len(context.split())
        
        if concept_complexity >= 3 or context_complexity > 50:
            return 'hard'
        elif concept_complexity == 2 or context_complexity > 25:
            return 'medium'
        else:
            return 'easy'