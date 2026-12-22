export interface Settings {
  business_name: string; use_company_logo: boolean; brand_colour: string; welcome_heading: string;
  welcome_description: string; thank_you: string; business_profile_name: string; google_review_url: string;
  enabled: boolean; show_name: boolean; show_phone: boolean; questions: string[]; privacy_notice: string; consent_required: boolean;
}
export interface Suggestion { id: string; prompt: string; language: string; category: string; active: boolean }
export interface Campaign { id: string; name: string; description: string; active: boolean }
export interface Feedback {
  id: string; rating: number; name: string; phone: string; comment: string; created_at: string;
  campaign_id: string | null; follow_up_required: boolean; assignee_id: string | null;
  follow_up_status: string; answers: [string, string][]; consent: boolean; privacy_notice: string;
  notes?: { text: string; actor_id: string; created_at: string }[];
}
export interface FeedbackList { items: Feedback[]; total: number; page: number; page_size: number }
export interface Overview { total: number; average: number; distribution: Record<string, number>; trends: {id: string; count: number}[]; scans: number; google_clicks: number; recent: Feedback[] }
export interface Preview { rows: Omit<Suggestion, "id">[]; total: number; errors: {row: number; message: string}[]; duplicate_rows: number[] }
export interface PublicReview extends Settings { visit_token: string; logo_url: string | null; suggestions: Omit<Suggestion, "id" | "active">[] }
