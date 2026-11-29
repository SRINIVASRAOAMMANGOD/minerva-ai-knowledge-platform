import { apiClient } from './client';
import type {
  AnswerResponse,
  Conversation,
  DocumentItem,
  PaginatedConversations,
  PaginatedMessages,
} from '../types/api';

export const chatApi = {
  listConversations: async (limit = 50, offset = 0) => {
    const { data } = await apiClient.get<PaginatedConversations>('/conversations', {
      params: { limit, offset },
    });
    return data;
  },

  createConversation: async (title = 'New Conversation', modelId?: string | null) => {
    const { data } = await apiClient.post<Conversation>('/conversations', {
      title,
      model_id: modelId || undefined,
    });
    return data;
  },

  getConversation: async (convId: number) => {
    const { data } = await apiClient.get<Conversation>(`/conversations/${convId}`);
    return data;
  },

  renameConversation: async (convId: number, title: string) => {
    const { data } = await apiClient.patch<Conversation>(`/conversations/${convId}`, { title });
    return data;
  },

  updateConversationModel: async (convId: number, modelId: string) => {
    const { data } = await apiClient.patch<Conversation>(`/conversations/${convId}`, {
      model_id: modelId,
    });
    return data;
  },

  deleteConversation: async (convId: number) => {
    await apiClient.delete(`/conversations/${convId}`);
  },

  getHistory: async (convId: number, limit = 100, offset = 0) => {
    const { data } = await apiClient.get<PaginatedMessages>(
      `/conversations/${convId}/history`,
      { params: { limit, offset } },
    );
    return data;
  },

  ask: async (payload: {
    question: string;
    conversation_id?: number | null;
    request_id?: string;
    model_id?: string | null;
  }) => {
    const { data } = await apiClient.post<AnswerResponse>('/ask', payload);
    return data;
  },

  listConversationDocuments: async (convId: number) => {
    const { data } = await apiClient.get<DocumentItem[]>(`/conversations/${convId}/documents`);
    return data;
  },

  attachDocument: async (convId: number, docId: number) => {
    await apiClient.post(`/conversations/${convId}/documents/${docId}`);
  },

  detachDocument: async (convId: number, docId: number) => {
    await apiClient.delete(`/conversations/${convId}/documents/${docId}`);
  },
};
