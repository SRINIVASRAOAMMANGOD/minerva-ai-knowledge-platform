import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '../contexts/AuthContext';
import { AppRoutes } from '../App';
import { authApi } from '../api/auth';
import { chatApi } from '../api/chat';
import { documentsApi } from '../api/documents';
import { modelsUsageApi } from '../api/modelsUsage';

vi.mock('../api/auth', () => ({
  authApi: {
    getMe: vi.fn(),
    getGuestSession: vi.fn(),
    login: vi.fn(),
    register: vi.fn(),
    startGuestSession: vi.fn(),
    logout: vi.fn(),
    endGuestSession: vi.fn(),
    updateMe: vi.fn(),
  },
}));

vi.mock('../api/chat', () => ({
  chatApi: {
    listConversations: vi.fn(),
    createConversation: vi.fn(),
    getConversation: vi.fn(),
    renameConversation: vi.fn(),
    updateConversationModel: vi.fn(),
    deleteConversation: vi.fn(),
    getHistory: vi.fn(),
    ask: vi.fn(),
    listConversationDocuments: vi.fn(),
    attachDocument: vi.fn(),
    detachDocument: vi.fn(),
  },
}));

vi.mock('../api/modelsUsage', () => ({
  modelsUsageApi: {
    getModels: vi.fn(),
    getUsage: vi.fn(),
  },
}));

vi.mock('../api/documents', () => ({
  documentsApi: {
    listLibrary: vi.fn(),
    upload: vi.fn(),
    getUploadStatus: vi.fn(),
    updateCategory: vi.fn(),
    getMetadata: vi.fn(),
    download: vi.fn(),
    retry: vi.fn(),
    delete: vi.fn(),
  },
}));

// jsdom doesn't implement scrollIntoView
Element.prototype.scrollIntoView = vi.fn();

function renderApp(initialPath = '/') {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[initialPath]}>
        <AuthProvider>
          <AppRoutes />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('Phase 9 React Frontend', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(authApi.getMe).mockRejectedValue(new Error('401'));
    vi.mocked(authApi.getGuestSession).mockRejectedValue(new Error('401'));
    vi.mocked(chatApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });
    vi.mocked(documentsApi.listLibrary).mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });
    vi.mocked(chatApi.listConversationDocuments).mockResolvedValue([]);
    vi.mocked(modelsUsageApi.getModels).mockResolvedValue({
      default_model_id: 'nvidia/nemotron-3.5-lightning:free',
      models: [
        {
          id: 'nvidia/nemotron-3.5-lightning:free',
          display_name: 'NVIDIA Nemotron 3.5 Lightning (Free)',
          description: 'Free model',
          category: 'free',
          is_free: true,
          enabled: true,
          eligible: true,
          input_price_per_1m: 0,
          output_price_per_1m: 0,
        },
      ],
    });
    vi.mocked(modelsUsageApi.getUsage).mockResolvedValue({
      actor_type: 'guest',
      requests_used: 1,
      requests_limit: 20,
      requests_remaining: 19,
      paid_spend_usd: 0,
      paid_budget_usd: 0,
      total_tokens: 150,
      by_model: [],
      history: [],
      reset_at: null,
      openrouter_account: null,
    });
  });

  it('opens directly to chat as a guest when unauthenticated, or redirects to login if guest init fails', async () => {
    vi.mocked(authApi.startGuestSession).mockResolvedValueOnce({
      id: 99,
      is_active: true,
      expires_at: new Date(Date.now() + 3600_000).toISOString(),
      created_at: new Date().toISOString(),
    });
    renderApp('/chat');
    expect(await screen.findByText(/What (would you like to explore|are we exploring)/i)).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Sign In' }).length).toBeGreaterThan(0);
    expect(screen.getByRole('link', { name: 'Register' })).toBeInTheDocument();
  });

  it('redirects to login if automatic guest initialization fails', async () => {
    vi.mocked(authApi.startGuestSession).mockRejectedValueOnce(new Error('503'));
    renderApp('/chat');
    expect(await screen.findByText('Sign in to DevDocs RAG')).toBeInTheDocument();
  });

  it('uploads and attaches a document through the chat plus button', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.startGuestSession).mockResolvedValueOnce({
      id: 100,
      is_active: true,
      expires_at: new Date(Date.now() + 3600_000).toISOString(),
      created_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.createConversation).mockResolvedValueOnce({
      id: 77,
      owner_id: null,
      guest_session_id: 100,
      title: 'guide.md',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
    vi.mocked(documentsApi.upload).mockResolvedValueOnce({
      filename: 'guide.md',
      chunks: 2,
      message: 'indexed',
      document_id: 12,
      status: 'processed',
    });
    vi.mocked(chatApi.attachDocument).mockResolvedValueOnce(undefined);
    vi.mocked(chatApi.getHistory).mockResolvedValue({
      items: [],
      total: 0,
      limit: 100,
      offset: 0,
    });

    renderApp('/chat');
    await screen.findByLabelText('Attach document');
    const fileInput = screen.getByLabelText('Upload document in chat') as HTMLInputElement;
    const file = new File(['# Guide'], 'guide.md', { type: 'text/markdown' });
    await user.upload(fileInput, file);

    expect(await screen.findByText('Completed: "guide.md" (2 chunks indexed).')).toBeInTheDocument();
    expect(chatApi.attachDocument).toHaveBeenCalledWith(77, 12);
  });

  it('handles login flow and displays error on invalid credentials', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.login).mockRejectedValueOnce(new Error('Invalid email or password.'));

    renderApp('/login');
    await screen.findByText('Sign in to DevDocs RAG');

    await user.type(screen.getByLabelText('Email'), 'alice@example.com');
    await user.type(screen.getByLabelText('Password'), 'WrongPass123!');
    await user.click(screen.getByRole('button', { name: 'Sign In' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid email or password.');

    vi.mocked(authApi.login).mockResolvedValueOnce({
      access_token: 'tok',
      refresh_token: 'ref',
      token_type: 'bearer',
      user: {
        id: 1,
        email: 'alice@example.com',
        full_name: 'Alice',
        is_active: true,
        is_guest: false,
        created_at: new Date().toISOString(),
      },
    });

    await user.click(screen.getByRole('button', { name: 'Sign In' }));
    expect(await screen.findByText(/What (would you like to explore|are we exploring)/i)).toBeInTheDocument();
  });

  it('handles registration flow', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.register).mockResolvedValueOnce({
      access_token: 'tok',
      refresh_token: 'ref',
      token_type: 'bearer',
      user: {
        id: 2,
        email: 'bob@example.com',
        full_name: 'Bob',
        is_active: true,
        is_guest: false,
        created_at: new Date().toISOString(),
      },
    });

    renderApp('/register');
    await screen.findByText('Create your account');

    await user.type(screen.getByLabelText('Full Name (optional)'), 'Bob');
    await user.type(screen.getByLabelText('Email'), 'bob@example.com');
    await user.type(screen.getByLabelText('Password (min 8 characters)'), 'StrongPass123!');
    await user.click(screen.getByRole('button', { name: 'Create Account' }));

    expect(await screen.findByText(/What (would you like to explore|are we exploring)/i)).toBeInTheDocument();
  });

  it('initializes guest session and allows sending a message with source citations', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.startGuestSession).mockResolvedValue({
      id: 10,
      is_active: true,
      expires_at: new Date(Date.now() + 3600_000).toISOString(),
      created_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.createConversation).mockResolvedValueOnce({
      id: 55,
      owner_id: null,
      guest_session_id: 10,
      title: 'What is Qdrant?',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.ask).mockResolvedValueOnce({
      answer: 'Qdrant is a vector database.',
      sources: ['qdrant_ops.md'],
      conversation_id: 55,
    });
    vi.mocked(chatApi.getHistory).mockResolvedValue({
      items: [
        {
          id: 1,
          conversation_id: 55,
          role: 'user',
          content: 'What is Qdrant?',
          sources: [],
          created_at: new Date().toISOString(),
        },
        {
          id: 2,
          conversation_id: 55,
          role: 'assistant',
          content: 'Qdrant is a vector database.',
          sources: ['qdrant_ops.md'],
          created_at: new Date().toISOString(),
        },
      ],
      total: 2,
      limit: 100,
      offset: 0,
    });

    renderApp('/login');
    await user.click(await screen.findByRole('button', { name: 'Continue as Guest' }));

    const input = await screen.findByLabelText('Message input');
    await user.type(input, 'What is Qdrant?');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    expect(await screen.findByText('Qdrant is a vector database.')).toBeInTheDocument();
    expect(screen.getByText('qdrant_ops.md')).toBeInTheDocument();
  });

  it('renders document library, supports upload validation, retry, and deletion', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.getMe).mockResolvedValue({
      id: 1,
      email: 'alice@example.com',
      full_name: 'Alice',
      is_active: true,
      is_guest: false,
      created_at: new Date().toISOString(),
    });
    vi.mocked(documentsApi.listLibrary).mockResolvedValue({
      items: [
        {
          id: 9,
          owner_id: 1,
          guest_session_id: null,
          filename: 'failed_guide.pdf',
          file_type: 'pdf',
          file_size: 2048,
          content_type: 'application/pdf',
          chroma_doc_name: 'user_1::abc',
          chunk_count: 0,
          status: 'failed',
          error_message: 'Embedding timeout',
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.mocked(documentsApi.retry).mockResolvedValueOnce({
      filename: 'failed_guide.pdf',
      chunks: 4,
      message: 'indexed',
      document_id: 9,
      status: 'processed',
    });
    vi.mocked(documentsApi.delete).mockResolvedValueOnce(undefined);

    renderApp('/documents');
    expect(await screen.findByText('failed_guide.pdf')).toBeInTheDocument();
    expect(screen.getByText('Embedding timeout')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Retry failed_guide.pdf' }));
    await waitFor(() => expect(documentsApi.retry).toHaveBeenCalledWith(9));

    await user.click(screen.getByRole('button', { name: 'Delete failed_guide.pdf' }));
    await waitFor(() => expect(documentsApi.delete).toHaveBeenCalledWith(9));
  });

  it('supports responsive mobile navigation drawer toggle', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.getMe).mockResolvedValue({
      id: 1,
      email: 'alice@example.com',
      full_name: 'Alice',
      is_active: true,
      is_guest: false,
      created_at: new Date().toISOString(),
    });

    renderApp('/chat');
    const openBtn = await screen.findByRole('button', { name: 'Open navigation' });
    await user.click(openBtn);
    expect(screen.getByRole('button', { name: 'Close navigation' })).toBeInTheDocument();
  });

  it('renders model selector, attachment menu with library picker, and usage dashboard', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.getMe).mockResolvedValue({
      id: 1,
      email: 'alice@example.com',
      full_name: 'Alice',
      is_active: true,
      is_guest: false,
      created_at: new Date().toISOString(),
    });
    vi.mocked(documentsApi.listLibrary).mockResolvedValue({
      items: [
        {
          id: 42,
          owner_id: 1,
          guest_session_id: null,
          filename: 'library_doc.md',
          file_type: 'md',
          file_size: 512,
          content_type: 'text/markdown',
          chroma_doc_name: 'user_1::lib',
          chunk_count: 2,
          status: 'processed',
          error_message: null,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      ],
      total: 1,
      limit: 50,
      offset: 0,
    });
    vi.mocked(chatApi.createConversation).mockResolvedValueOnce({
      id: 88,
      owner_id: 1,
      guest_session_id: null,
      title: 'library_doc.md',
      model_id: 'nvidia/nemotron-3.5-lightning:free',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });

    renderApp('/chat');
    expect(await screen.findByLabelText('Select model')).toBeInTheDocument();

    // Open + attachment menu -> Choose from Document Library -> Attach
    await user.click(screen.getByRole('button', { name: 'Attach document' }));
    await user.click(await screen.findByRole('button', { name: 'Choose from Document Library' }));
    expect(await screen.findByText('library_doc.md')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Attach' }));
    await waitFor(() => expect(chatApi.attachDocument).toHaveBeenCalledWith(88, 42));

    // Navigate to Usage & Quotas dashboard
    await user.click(screen.getByRole('link', { name: /Usage & Quotas/i }));
    expect(await screen.findByText('1 / 20')).toBeInTheDocument();
  });

  it('starts a fresh guest session on page refresh without restoring previous conversation', async () => {
    vi.mocked(authApi.getMe).mockRejectedValueOnce(new Error('401'));
    vi.mocked(authApi.startGuestSession).mockResolvedValueOnce({
      id: 99,
      is_active: true,
      expires_at: new Date(Date.now() + 1800_000).toISOString(),
      created_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });

    renderApp('/chat/16');

    expect(await screen.findByPlaceholderText(/Ask a question/i)).toBeInTheDocument();
    expect(authApi.startGuestSession).toHaveBeenCalledTimes(1);
    expect(authApi.getGuestSession).not.toHaveBeenCalled();
    expect(chatApi.getConversation).not.toHaveBeenCalled();
  });

  it('preserves registered-user conversation on page refresh', async () => {
    vi.mocked(authApi.getMe).mockResolvedValueOnce({
      id: 1,
      email: 'alice@example.com',
      full_name: 'Alice',
      is_active: true,
      is_guest: false,
      created_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.listConversations).mockResolvedValue({
      items: [
        {
          id: 16,
          owner_id: 1,
          guest_session_id: null,
          title: 'Saved Chat',
          model_id: 'google/gemini-2.5-flash-lite',
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        },
      ],
      total: 1,
      limit: 20,
      offset: 0,
    });
    vi.mocked(chatApi.getConversation).mockResolvedValueOnce({
      id: 16,
      owner_id: 1,
      guest_session_id: null,
      title: 'Saved Chat',
      model_id: 'google/gemini-2.5-flash-lite',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.getHistory).mockResolvedValueOnce({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });
    vi.mocked(chatApi.listConversationDocuments).mockResolvedValueOnce([]);

    renderApp('/chat/16');

    await waitFor(() => expect(chatApi.getConversation).toHaveBeenCalledWith(16));
    expect(authApi.startGuestSession).not.toHaveBeenCalled();
  });

  it('shows document category selector and Others custom description box on upload', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.getMe).mockResolvedValueOnce({
      id: 1,
      email: 'alice@example.com',
      full_name: 'Alice',
      is_active: true,
      is_guest: false,
      created_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });
    vi.mocked(chatApi.createConversation).mockResolvedValueOnce({
      id: 78,
      owner_id: 1,
      guest_session_id: null,
      title: 'study.txt',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
    vi.mocked(documentsApi.upload).mockResolvedValueOnce({
      filename: 'study.txt',
      chunks: 1,
      message: 'indexed',
      document_id: 21,
      status: 'processed',
      category: 'others',
      category_description: 'Exam study notes',
    });

    renderApp('/chat');

    await user.click(await screen.findByRole('button', { name: 'Attach document' }));
    const catSelect = await screen.findByLabelText('Document category');
    await user.selectOptions(catSelect, 'others');
    const descBox = await screen.findByLabelText('Custom document purpose description');
    await user.type(descBox, 'Exam study notes');

    const fileInput = document.querySelector('input[type="file"]') as HTMLInputElement;
    const file = new File(['notes'], 'study.txt', { type: 'text/plain' });
    await user.upload(fileInput, file);

    await waitFor(() =>
      expect(documentsApi.upload).toHaveBeenCalledWith(
        file,
        undefined,
        'others',
        'Exam study notes',
        expect.any(String),
      ),
    );
  });

  it('immediately refreshes quota indicator after sending a chat message', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.getMe).mockResolvedValueOnce({
      id: 1,
      email: 'alice@example.com',
      full_name: 'Alice',
      is_active: true,
      is_guest: false,
      created_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });
    vi.mocked(modelsUsageApi.getUsage)
      .mockResolvedValueOnce({
        actor_type: 'user',
        requests_used: 0,
        requests_limit: 50,
        requests_remaining: 50,
        paid_spend_usd: 0,
        paid_budget_usd: 5,
        total_tokens: 0,
        by_model: [],
        history: [],
        reset_at: null,
        openrouter_account: null,
      })
      .mockResolvedValue({
        actor_type: 'user',
        requests_used: 1,
        requests_limit: 50,
        requests_remaining: 49,
        paid_spend_usd: 0,
        paid_budget_usd: 5,
        total_tokens: 25,
        by_model: [],
        history: [],
        reset_at: null,
        openrouter_account: null,
      });
    vi.mocked(chatApi.createConversation).mockResolvedValueOnce({
      id: 91,
      owner_id: 1,
      guest_session_id: null,
      title: 'Hello',
      model_id: 'nvidia/nemotron-3.5-lightning:free',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.ask).mockResolvedValueOnce({
      answer: 'Hi there!',
      sources: [],
      conversation_id: 91,
      model_id: 'nvidia/nemotron-3.5-lightning:free',
    });
    vi.mocked(chatApi.getHistory).mockResolvedValue({
      items: [
        {
          id: 1,
          conversation_id: 91,
          role: 'user',
          content: 'Hello',
          sources: [],
          created_at: new Date().toISOString(),
        },
        {
          id: 2,
          conversation_id: 91,
          role: 'assistant',
          content: 'Hi there!',
          sources: [],
          created_at: new Date().toISOString(),
        },
      ],
      total: 2,
      limit: 50,
      offset: 0,
    });
    vi.mocked(chatApi.listConversationDocuments).mockResolvedValue([]);

    renderApp('/chat');

    expect(await screen.findByText(/Quota: 0\/50 free requests/i)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Message input'), 'Hello');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    expect(await screen.findByText(/Quota: 1\/50 free requests/i)).toBeInTheDocument();
  });

  it('closes attachment menu on Escape, outside click, and typing', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.getMe).mockResolvedValueOnce({
      id: 1,
      email: 'alice@example.com',
      full_name: 'Alice',
      is_active: true,
      is_guest: false,
      created_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });

    renderApp('/chat');

    const attachBtn = await screen.findByRole('button', { name: 'Attach document' });

    // 1. Escape closes menu
    await user.click(attachBtn);
    expect(screen.getByRole('button', { name: 'Upload from device' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('button', { name: 'Upload from device' })).not.toBeInTheDocument();

    // 2. Typing closes menu
    await user.click(attachBtn);
    expect(screen.getByRole('button', { name: 'Upload from device' })).toBeInTheDocument();
    await user.type(screen.getByLabelText('Message input'), 'hello');
    expect(screen.queryByRole('button', { name: 'Upload from device' })).not.toBeInTheDocument();

    // 3. Outside click closes menu
    await user.click(attachBtn);
    expect(screen.getByRole('button', { name: 'Upload from device' })).toBeInTheDocument();
    await user.click(screen.getByLabelText('Message input'));
    expect(screen.queryByRole('button', { name: 'Upload from device' })).not.toBeInTheDocument();
  });

  it('supports multi-file upload with partial failure retry without re-uploading succeeded files', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.getMe).mockResolvedValueOnce({
      id: 1,
      email: 'alice@example.com',
      full_name: 'Alice',
      is_active: true,
      is_guest: false,
      created_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });
    vi.mocked(chatApi.createConversation).mockResolvedValueOnce({
      id: 95,
      owner_id: 1,
      guest_session_id: null,
      title: 'a.txt',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
    vi.mocked(documentsApi.upload)
      .mockResolvedValueOnce({
        filename: 'a.txt',
        chunks: 1,
        message: 'indexed',
        document_id: 101,
        status: 'processed',
      })
      .mockRejectedValueOnce(new Error('Network timeout'))
      .mockResolvedValueOnce({
        filename: 'b.txt',
        chunks: 2,
        message: 'indexed',
        document_id: 102,
        status: 'processed',
      });

    renderApp('/chat');

    const fileInput = (await screen.findByLabelText('Upload document in chat')) as HTMLInputElement;
    const f1 = new File(['alpha'], 'a.txt', { type: 'text/plain' });
    const f2 = new File(['beta'], 'b.txt', { type: 'text/plain' });
    await user.upload(fileInput, [f1, f2]);

    expect(await screen.findByText('Completed: "a.txt" (1 chunks indexed).')).toBeInTheDocument();
    const retryBtn = await screen.findByRole('button', { name: 'Retry upload b.txt' });
    expect(documentsApi.upload).toHaveBeenCalledTimes(2);

    await user.click(retryBtn);
    expect(await screen.findByText('Completed: "b.txt" (2 chunks indexed).')).toBeInTheDocument();
    expect(documentsApi.upload).toHaveBeenCalledTimes(3);
  });

  it('supports Back to Chat navigation from Profile & Settings', async () => {
    const user = userEvent.setup();
    vi.mocked(authApi.getMe).mockResolvedValueOnce({
      id: 1,
      email: 'alice@example.com',
      full_name: 'Alice',
      is_active: true,
      is_guest: false,
      created_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.listConversations).mockResolvedValue({
      items: [],
      total: 0,
      limit: 20,
      offset: 0,
    });
    vi.mocked(chatApi.getConversation).mockResolvedValue({
      id: 16,
      owner_id: 1,
      guest_session_id: null,
      title: 'Saved Chat',
      created_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
    });
    vi.mocked(chatApi.getHistory).mockResolvedValue({
      items: [],
      total: 0,
      limit: 50,
      offset: 0,
    });
    vi.mocked(chatApi.listConversationDocuments).mockResolvedValue([]);

    renderApp('/chat/16');

    const profileLink = (await screen.findAllByRole('link', { name: /Alice/i }))[0];
    await user.click(profileLink);
    expect(await screen.findByText('Profile & Settings')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Go back' })).toBeInTheDocument();

    await user.click(screen.getByRole('link', { name: /Back to Chat/i }));
    await waitFor(() => expect(chatApi.getConversation).toHaveBeenCalledWith(16));
  });
});
