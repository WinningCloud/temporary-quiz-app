import os
import re
import json
import logging
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path
import nltk
from nltk.tokenize import sent_tokenize, word_tokenize
from nltk.corpus import stopwords
import spacy

try:
    nltk.download('punkt')
    nltk.download('stopwords')
    nltk.download('wordnet')
except:
    pass

from config import settings

logger = logging.getLogger(__name__)

class DocumentProcessor:
    """Advanced document processor for extracting meaningful content"""
    
    def __init__(self):
        self.stop_words = set(stopwords.words('english'))
        try:
            self.nlp = spacy.load("en_core_web_sm")
        except:
            self.nlp = None
        
        self.academic_keywords = {
            'physics': ['force', 'energy', 'mass', 'velocity', 'acceleration', 'quantum', 'thermodynamics'],
            'math': ['equation', 'function', 'derivative', 'integral', 'matrix', 'probability', 'statistics'],
            'biology': ['cell', 'dna', 'protein', 'evolution', 'ecosystem', 'genetics', 'metabolism'],
            'chemistry': ['atom', 'molecule', 'reaction', 'bond', 'organic', 'inorganic', 'periodic'],
            'computer_science': ['algorithm', 'programming', 'database', 'network', 'software', 'hardware'],
            'history': ['century', 'revolution', 'war', 'empire', 'civilization', 'government'],
            'literature': ['character', 'theme', 'symbolism', 'narrative', 'poetry', 'fiction']
        }
    
    def extract_text_from_pdf(self, filepath: str) -> str:
        """Extract text from PDF with proper formatting"""
        try:
            from pypdf import PdfReader
            reader = PdfReader(filepath)
            text = ""
            
            for page_num, page in enumerate(reader.pages):
                page_text = page.extract_text()
                if page_text:
                    # Clean and structure page text
                    page_text = self._clean_text(page_text)
                    # Add page marker for context
                    text += f"[Page {page_num + 1}]\n{page_text}\n\n"
            
            return text.strip()
            
        except Exception as e:
            logger.error(f"Error extracting PDF text: {str(e)}")
            raise
    
    def extract_text_from_txt(self, filepath: str) -> str:
        """Extract text from plain text file"""
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                text = f.read()
            return self._clean_text(text)
        except Exception as e:
            logger.error(f"Error extracting text file: {str(e)}")
            raise
    
    def extract_text_from_docx(self, filepath: str) -> str:
        """Extract text from DOCX file"""
        try:
            from docx import Document
            doc = Document(filepath)
            text = "\n".join([paragraph.text for paragraph in doc.paragraphs])
            return self._clean_text(text)
        except Exception as e:
            logger.error(f"Error extracting DOCX text: {str(e)}")
            raise
    
    def _clean_text(self, text: str) -> str:
        """Clean and normalize text"""
        # Remove excessive whitespace
        text = re.sub(r'\s+', ' ', text)
        # Remove special characters but keep punctuation
        text = re.sub(r'[^\w\s.,!?;:()-]', ' ', text)
        # Fix multiple spaces
        text = re.sub(r'\s+', ' ', text)
        # Fix multiple newlines
        text = re.sub(r'\n\s*\n', '\n\n', text)
        return text.strip()
    
    def extract_topics(self, text: str, max_topics: int = 10) -> List[str]:
        """Extract meaningful topics from text"""
        # Split into sentences
        sentences = sent_tokenize(text[:5000])  # Use first 5000 chars for topic extraction
        
        # Extract candidate phrases
        candidates = []
        for sentence in sentences:
            # Look for section headers
            if len(sentence) < 100 and sentence.endswith(':'):
                candidates.append(sentence.strip(':').strip())
            
            # Look for capitalized phrases (potential proper nouns/topics)
            words = word_tokenize(sentence)
            for i, word in enumerate(words):
                if word.istitle() and len(word) > 3:
                    # Check if it's part of a multi-word topic
                    if i > 0 and words[i-1].istitle():
                        topic = f"{words[i-1]} {word}"
                        if topic not in candidates:
                            candidates.append(topic)
        
        # Filter and rank candidates
        filtered = []
        for candidate in candidates:
            # Remove stopwords-only candidates
            candidate_words = candidate.lower().split()
            if any(word not in self.stop_words for word in candidate_words):
                # Check against academic keywords
                for domain, keywords in self.academic_keywords.items():
                    if any(keyword in candidate.lower() for keyword in keywords):
                        filtered.append(candidate)
                        break
        
        # Deduplicate and return
        unique = list(set(filtered))
        return unique[:max_topics]
    
    def chunk_text(self, text: str, chunk_size: int = None, chunk_overlap: int = None) -> List[Dict[str, Any]]:
        """Intelligently chunk text with semantic boundaries"""
        if chunk_size is None:
            chunk_size = settings.CHUNK_SIZE
        if chunk_overlap is None:
            chunk_overlap = settings.CHUNK_OVERLAP
        
        sentences = sent_tokenize(text)
        chunks = []
        current_chunk = []
        current_length = 0
        
        for i, sentence in enumerate(sentences):
            sentence_length = len(sentence)
            
            if current_length + sentence_length > chunk_size and current_chunk:
                # Save current chunk
                chunk_text = ' '.join(current_chunk)
                chunks.append({
                    'text': chunk_text,
                    'start_sentence': i - len(current_chunk),
                    'end_sentence': i - 1,
                    'length': len(chunk_text)
                })
                
                # Start new chunk with overlap
                overlap_size = chunk_overlap
                overlap_chunk = []
                overlap_length = 0
                
                # Add sentences from end of previous chunk for overlap
                for j in range(len(current_chunk) - 1, -1, -1):
                    if overlap_length + len(current_chunk[j]) <= overlap_size:
                        overlap_chunk.insert(0, current_chunk[j])
                        overlap_length += len(current_chunk[j])
                    else:
                        break
                
                current_chunk = overlap_chunk
                current_length = overlap_length
            
            current_chunk.append(sentence)
            current_length += sentence_length
        
        # Add last chunk
        if current_chunk:
            chunk_text = ' '.join(current_chunk)
            chunks.append({
                'text': chunk_text,
                'start_sentence': len(sentences) - len(current_chunk),
                'end_sentence': len(sentences) - 1,
                'length': len(chunk_text)
            })
        
        return chunks
    
    def extract_key_concepts(self, text: str, max_concepts: int = 20) -> List[str]:
        """Extract key concepts using NLP"""
        if not self.nlp:
            return self.extract_topics(text, max_concepts)
        
        doc = self.nlp(text[:3000])  # Process first 3000 chars for efficiency
        concepts = []
        
        # Extract nouns and noun phrases
        for chunk in doc.noun_chunks:
            if len(chunk.text) > 2 and len(chunk.text) < 50:
                concept = chunk.text.strip()
                if concept not in concepts:
                    concepts.append(concept)
        
        # Extract named entities
        for ent in doc.ents:
            if ent.label_ in ['PERSON', 'ORG', 'GPE', 'LOC', 'PRODUCT', 'EVENT', 'WORK_OF_ART']:
                if ent.text not in concepts:
                    concepts.append(ent.text)
        
        return concepts[:max_concepts]
    
    def analyze_document_structure(self, text: str) -> Dict[str, Any]:
        """Analyze document structure and content"""
        lines = text.split('\n')
        structure = {
            'total_pages': text.count('[Page'),
            'paragraphs': text.count('\n\n'),
            'sections': [],
            'key_headings': []
        }
        
        # Detect sections and headings
        for line in lines:
            line = line.strip()
            if line and len(line) < 150:  # Likely a heading
                # Check if it looks like a section header
                if (line.isupper() or 
                    line.endswith(':') or 
                    re.match(r'^(Chapter|Section|Unit|Part)\s+\d+', line, re.IGNORECASE)):
                    structure['key_headings'].append(line)
        
        return structure