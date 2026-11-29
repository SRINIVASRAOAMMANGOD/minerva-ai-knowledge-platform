export interface DocumentCategoryOption {
  id: string;
  label: string;
  description: string;
}

export const DOCUMENT_CATEGORIES: DocumentCategoryOption[] = [
  {
    id: 'technical',
    label: 'Technical / Engineering',
    description: 'Architecture docs, codebases, APIs, DevOps, and troubleshooting.',
  },
  {
    id: 'academic',
    label: 'Academic / Educational',
    description: 'Lectures, textbooks, study guides, and exam preparation.',
  },
  {
    id: 'business',
    label: 'Business / Professional',
    description: 'Reports, proposals, financial summaries, and strategy decks.',
  },
  {
    id: 'legal',
    label: 'Legal / Policies / Regulations',
    description: 'Contracts, compliance policies, terms, and regulations.',
  },
  {
    id: 'general',
    label: 'General / Personal Documents',
    description: 'Notes, manuals, personal files, and general reference.',
  },
  {
    id: 'others',
    label: 'Others',
    description: 'Custom document type with your own purpose description.',
  },
];

export function getCategoryLabel(categoryId?: string | null): string {
  const found = DOCUMENT_CATEGORIES.find((c) => c.id === categoryId);
  return found ? found.label : 'General / Personal Documents';
}
