import os
import json
import logging
import numpy as np
from typing import List, Dict, Any, Optional, Tuple
from pathlib import Path
import pickle
from datetime import datetime

from sentence_transformers import SentenceTransformer
import faiss
from sklearn.metrics.pairwise import cosine_similarity

from config import settings

logger = logging.getLogger(__name__)

class RAGEngine:
    """Advanced RAG engine for semantic search and question generation"""
    
    def __init__(self, model_name: str = None):
        self.model_name = model_name or settings.EMBEDDING_MODEL
        self.embedding_model = None
        self.index = None
        self.chunks = []
        self.metadata = []
        self.documents = {}
        
        self._initialize_model()
    
    def _initialize_model(self):
        """Initialize the embedding model"""
        try:
            self.embedding_model = SentenceTransformer(self.model_name)
            logger.info(f"Loaded embedding model: {self.model_name}")
        except Exception as e:
            logger.error(f"Failed to load sentence transformer: {str(e)}")
            # Fallback to a simpler embedding method
            self.embedding_model = None
    
    def create_embeddings(self, chunks: List[Dict[str, Any]]) -> np.ndarray:
        """Create embeddings for text chunks"""
        if not chunks:
            return np.array([])
        
        texts = [chunk['text'] for chunk in chunks]
        
        if self.embedding_model:
            embeddings = self.embedding_model.encode(texts, show_progress_bar=False)
        else:
            # Fallback to TF-IDF like embeddings
            embeddings = self._create_simple_embeddings(texts)
        
        return embeddings
    
    def _create_simple_embeddings(self, texts: List[str]) -> np.ndarray:
        """Create simple embeddings as fallback"""
        from sklearn.feature_extraction.text import TfidfVectorizer
        vectorizer = TfidfVectorizer(max_features=1000, stop_words='english')
        embeddings = vectorizer.fit_transform(texts).toarray()
        return embeddings
    
    def build_index(self, embeddings: np.ndarray):
        """Build FAISS index for efficient similarity search"""
        if embeddings.size == 0:
            return
        
        dimension = embeddings.shape[1]
        self.index = faiss.IndexFlatIP(dimension)  # Inner product (cosine similarity)
        
        # Normalize embeddings for cosine similarity
        faiss.normalize_L2(embeddings)
        self.index.add(embeddings)
    
    def add_document(self, document_id: str, chunks: List[Dict[str, Any]], 
                     embeddings: np.ndarray, metadata: Dict[str, Any]):
        """Add a document to the RAG system"""
        if not self.index:
            self.build_index(embeddings)
        else:
            # Normalize and add to existing index
            faiss.normalize_L2(embeddings)
            self.index.add(embeddings)
        
        # Store chunks and metadata
        start_idx = len(self.chunks)
        self.chunks.extend([chunk['text'] for chunk in chunks])
        
        # Store metadata with document references
        for i, chunk in enumerate(chunks):
            self.metadata.append({
                'document_id': document_id,
                'chunk_index': i,
                'global_index': start_idx + i,
                'document_metadata': metadata,
                'chunk_metadata': chunk
            })
        
        self.documents[document_id] = {
            'chunk_count': len(chunks),
            'metadata': metadata,
            'added_at': datetime.now()
        }
    
    def search(self, query: str, top_k: int = 5, 
               threshold: float = None) -> List[Dict[str, Any]]:
        """Search for similar chunks"""
        if not self.index or not self.chunks:
            return []
        
        if threshold is None:
            threshold = settings.SIMILARITY_THRESHOLD
        
        # Create query embedding
        if self.embedding_model:
            query_embedding = self.embedding_model.encode([query])
        else:
            query_embedding = self._create_simple_embeddings([query])
        
        # Normalize for cosine similarity
        faiss.normalize_L2(query_embedding)
        
        # Search
        distances, indices = self.index.search(query_embedding, min(top_k * 2, len(self.chunks)))
        
        results = []
        for dist, idx in zip(distances[0], indices[0]):
            if idx < 0 or idx >= len(self.chunks):
                continue
            
            similarity = float(dist)
            if similarity < threshold:
                continue
            
            metadata = self.metadata[idx]
            results.append({
                'chunk': self.chunks[idx],
                'similarity': similarity,
                'document_id': metadata['document_id'],
                'chunk_index': metadata['chunk_index'],
                'metadata': metadata['chunk_metadata'],
                'document_metadata': metadata['document_metadata']
            })
            
            if len(results) >= top_k:
                break
        
        return results
    
    def retrieve_relevant_context(self, topic: str, max_chunks: int = 3) -> List[str]:
        """Retrieve relevant context for a given topic"""
        results = self.search(topic, top_k=max_chunks)
        return [result['chunk'] for result in results]
    
    def get_document_summary(self, document_id: str) -> Dict[str, Any]:
        """Get summary of a document in the RAG system"""
        if document_id not in self.documents:
            return {}
        
        doc_info = self.documents[document_id]
        
        # Find all chunks for this document
        doc_chunks = []
        for meta in self.metadata:
            if meta['document_id'] == document_id:
                doc_chunks.append({
                    'text': self.chunks[meta['global_index']],
                    'metadata': meta['chunk_metadata']
                })
        
        # Extract key information
        all_text = ' '.join([chunk['text'] for chunk in doc_chunks[:10]])  # First 10 chunks
        from .processor import DocumentProcessor
        processor = DocumentProcessor()
        
        return {
            'document_id': document_id,
            'chunk_count': len(doc_chunks),
            'topics': processor.extract_topics(all_text),
            'key_concepts': processor.extract_key_concepts(all_text),
            'added_at': doc_info['added_at'],
            'metadata': doc_info['metadata']
        }
    
    def save_index(self, filepath: str):
        """Save the RAG index to disk"""
        if not self.index:
            return
        
        data = {
            'chunks': self.chunks,
            'metadata': self.metadata,
            'documents': self.documents,
            'model_name': self.model_name
        }
        
        # Save FAISS index
        faiss.write_index(self.index, f"{filepath}.faiss")
        
        # Save metadata
        with open(f"{filepath}.pkl", 'wb') as f:
            pickle.dump(data, f)
        
        logger.info(f"Saved RAG index to {filepath}")
    
    def load_index(self, filepath: str) -> bool:
        """Load RAG index from disk"""
        try:
            # Load FAISS index
            self.index = faiss.read_index(f"{filepath}.faiss")
            
            # Load metadata
            with open(f"{filepath}.pkl", 'rb') as f:
                data = pickle.load(f)
            
            self.chunks = data['chunks']
            self.metadata = data['metadata']
            self.documents = data['documents']
            self.model_name = data.get('model_name', settings.EMBEDDING_MODEL)
            
            logger.info(f"Loaded RAG index from {filepath}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to load RAG index: {str(e)}")
            return False