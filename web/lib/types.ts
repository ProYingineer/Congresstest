export type MetricKey =
  | "substance_ratio"
  | "topic_diversity_entropy"
  | "committee_focus_ratio"
  | "bill_pass_rate"
  | "avg_diff_char_ratio"
  | "bipartisan_rate"
  | "party_loyalty_rate"
  | "controversial_absence_rate"
  | "long_term_focus_ratio";

export interface MetricMeta {
  key: MetricKey;
  dimension: string;
  label: string;
  unit: "ratio" | "index";
}

export interface Meta {
  term: number;
  sessions: string[];
  generated_at: string;
  git_sha: string | null;
  metrics: MetricMeta[];
  source_counts: Record<string, number>;
}

export interface Legislator {
  legislator_id: string;
  name: string;
  party: string;
  caucus: string | null;
  is_ruling_party: boolean;
  constituency: string | null;
  current_committee: string | null;
  is_active: boolean;
  photo_url: string | null;
  source_url: string;
}

export type PR = Partial<Record<MetricKey, number>>;

export interface SnapshotRow extends Partial<Record<MetricKey, number | null>> {
  legislator_id: string;
  bill_third_reading_rate: number | null;
  n_speech_chars: number;
  n_substantive_chars: number;
  n_bills: number;
  n_votes_cast: number;
  n_controversial_votes: number;
  topic_distribution: Record<string, number> | null;
  pr_all_legislators: PR;
  pr_same_camp: PR;
}

export interface LegislatorDetail {
  legislator: Legislator;
  committees: { session_id: string; committee_name: string }[];
  metrics: (SnapshotRow & { session_id: string; updated_at: string })[];
  bills: {
    bill_id: string; title: string; proposal_date: string; status: string | null;
    diff_char_ratio: number | null; is_bipartisan: boolean; reached_review: boolean;
    passed_third: boolean; is_punctuation_only: boolean; source_url: string;
  }[];
  controversial_votes: {
    vote_id: string; vote_date: string; subject: string; choice: string;
    is_party_majority_aligned: boolean | null; vote_margin_ratio: number;
    yes_count: number; no_count: number; abstain_count: number; source_url: string;
  }[];
  dissent_votes: { vote_id: string; vote_date: string; subject: string; choice: string; source_url: string }[];
  sample_segments: {
    segment_id: string; meeting_date: string; committee_name: string; raw_text: string;
    speech_type: string; citation_count: number; topic_tags: string[]; source_url: string;
  }[];
}
