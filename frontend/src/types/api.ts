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
  category?: string;
  category_description?: string | null;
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
  category?: string;
  category_description?: string | null;
}

export interface Conversation {
  id: number;
  owner_id: number | null;
  guest_session_id: number | null;
  title: string;
  model_id?: string | null;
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
  model_id?: string | null;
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
  model_id?: string | null;
}

export interface ApprovedModel {
  id: string;
  display_name: string;
  description: string;
  category: 'free' | 'balanced' | 'premium' | string;
  is_free: boolean;
  enabled: boolean;
  eligible: boolean;
  input_price_per_1m: number;
  output_price_per_1m: number;
}

export interface ModelsResponse {
  models: ApprovedModel[];
  default_model_id: string;
}

export interface UsageByModel {
  model_id: string;
  pricing_tier: string;
  requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost: number;
}

export interface UsageHistoryItem {
  id: number;
  model_id: string;
  pricing_tier: string;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost: number;
  cost_source: 'provider' | 'estimated' | string;
  status: 'success' | 'failed' | string;
  error_code: string | null;
  created_at: string;
}

export interface UsageSummary {
  actor_type: 'guest' | 'user' | string;
  requests_used: number;
  requests_limit: number;
  requests_remaining: number;
  paid_spend_usd: number;
  paid_budget_usd: number;
  total_tokens: number;
  by_model: UsageByModel[];
  history: UsageHistoryItem[];
  reset_at: string | null;
  openrouter_account: {
    label: string | null;
    usage_usd: number | null;
    limit_usd: number | null;
    is_free_tier: boolean | null;
    free_daily_used?: number | null;
    free_daily_limit?: number | null;
    free_daily_remaining?: number | null;
  } | null;
}

export interface HealthResponse {
  status: string;
  database: string;
  chromadb: string;
  qdrant: string | null;
}
