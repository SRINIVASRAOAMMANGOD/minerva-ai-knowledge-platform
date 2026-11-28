export interface User {
  id: number;
  email: string;
  full_name: string | null;
  is_active: boolean;
  is_guest: boolean;
  created_at: string;
}

export interface GuestSession {
  id: number;
  is_active: boolean;
  expires_at: string;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: User;
}

export interface DocumentItem {
  id: number;
  owner_id: number | null;
  guest_session_id: number | null;
  filename: string;
  file_type: 'pdf' | 'txt' | 'md' | string;
  file_size: number;
  content_type: string | null;
  chroma_doc_name: string;
  chunk_count: number;
  status: 'pending' | 'uploaded' | 'processing' | 'processed' | 'indexed' | 'failed' | string;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedDocuments {
  items: DocumentItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface UploadResponse {
  filename: string;
  chunks: number;
  message: string;
  document_id: number | null;
  status: string | null;
}

export interface Conversation {
  id: number;
  owner_id: number | null;
  guest_session_id: number | null;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface PaginatedConversations {
  items: Conversation[];
  total: number;
  limit: number;
  offset: number;
}

export interface Message {
  id: number;
  conversation_id: number;
  role: 'user' | 'assistant';
  content: string;
  sources: string[];
  created_at: string;
}

export interface PaginatedMessages {
  items: Message[];
  total: number;
  limit: number;
  offset: number;
}

export interface AnswerResponse {
  answer: string;
  sources: string[];
  conversation_id: number | null;
}

export interface HealthResponse {
  status: string;
  database: string;
  chromadb: string;
  qdrant: string | null;
}
