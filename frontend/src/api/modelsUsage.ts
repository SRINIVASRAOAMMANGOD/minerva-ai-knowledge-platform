import { apiClient } from './client';
import type { ModelsResponse, UsageSummary } from '../types/api';

export const modelsUsageApi = {
  getModels: async () => {
    const { data } = await apiClient.get<ModelsResponse>('/models');
    return data;
  },

  getUsage: async () => {
    const { data } = await apiClient.get<UsageSummary>('/usage');
    return data;
  },
};
