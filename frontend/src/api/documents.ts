import { apiClient } from './client';
import type { DocumentItem, PaginatedDocuments, UploadResponse } from '../types/api';

export const documentsApi = {
  listLibrary: async (params: {
    search?: string;
    status?: string;
    limit?: number;
    offset?: number;
  }) => {
    const { data } = await apiClient.get<PaginatedDocuments>('/documents/library', {
      params: {
        search: params.search || undefined,
        status: params.status || undefined,
        limit: params.limit ?? 20,
        offset: params.offset ?? 0,
      },
    });
    return data;
  },

  upload: async (
    file: File,
    onProgress?: (pct: number) => void,
    category?: string,
    categoryDescription?: string,
    uploadId?: string,
  ) => {
    const form = new FormData();
    form.append('file', file);
    if (category) {
      form.append('category', category);
    }
    if (category === 'others' && categoryDescription?.trim()) {
      form.append('category_description', categoryDescription.trim());
    }
    if (uploadId) {
      form.append('upload_id', uploadId);
    }
    const { data } = await apiClient.post<UploadResponse>('/upload', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
      onUploadProgress: (evt) => {
        if (onProgress && evt.total) {
          onProgress(Math.round((evt.loaded * 100) / evt.total));
        }
      },
    });
    return data;
  },

  getUploadStatus: async (uploadId: string) => {
    const { data } = await apiClient.get<{
      upload_id: string;
      stage: string;
      label: string;
      error?: string | null;
      document_id?: number | null;
    }>(`/upload/status/${encodeURIComponent(uploadId)}`);
    return data;
  },

  updateCategory: async (
    docId: number,
    category: string,
    categoryDescription?: string | null,
  ) => {
    const { data } = await apiClient.patch<DocumentItem>(`/documents/${docId}/category`, {
      category,
      category_description: category === 'others' ? categoryDescription || null : null,
    });
    return data;
  },

  getMetadata: async (docId: number) => {
    const { data } = await apiClient.get<DocumentItem>(`/documents/${docId}`);
    return data;
  },

  download: async (docId: number, filename: string) => {
    const res = await apiClient.get<Blob>(`/documents/${docId}/download`, {
      responseType: 'blob',
    });
    const url = window.URL.createObjectURL(res.data);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  },

  retry: async (docId: number) => {
    const { data } = await apiClient.post<UploadResponse>(`/documents/${docId}/retry`);
    return data;
  },

  delete: async (docId: number) => {
    await apiClient.delete(`/documents/${docId}`);
  },
};
