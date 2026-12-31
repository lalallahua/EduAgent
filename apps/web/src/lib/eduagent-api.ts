import { api } from "./studio-api";

export type Material = {
  id: string;
  owner_id: string;
  course_id: string;
  asset_id: string;

  source_type: string;
  original_filename: string;

  status:
    | "uploaded"
    | "processing"
    | "ready"
    | "failed"
    | string;

  created_at: string;
  updated_at: string;
};


export type KnowledgeJob = {
  id: string;
  material_id: string;
  owner_id: string;

  job_type: string;

  status:
    | "queued"
    | "processing"
    | "succeeded"
    | "failed"
    | "cancelled"
    | string;

  stage: string;
  progress: number;

  attempt: number;
  max_attempts: number;

  trace_id: string | null;

  error_json: Record<string, unknown> | null;
  result_json: Record<string, unknown> | null;

  created_at: string;
  updated_at: string;

  started_at: string | null;
  finished_at: string | null;
};


export type MaterialChunk = {
  id: string;
  material_id: string;

  chunk_index: number;

  page_no: number | null;
  section: string | null;

  text: string;
  token_count: number;
};


export type SearchResult = {
  chunk_id: string;
  material_id: string;
  evidence_id: string;

  text: string;

  page_no: number | null;
  section: string | null;

  distance: number;
  similarity: number;

  retrieval_rank: number | null;
  retrieval_score: number | null;

  rerank_rank: number | null;
  rerank_score: number | null;

  locator: Record<string, unknown>;
};

export function listMaterials(courseId: string, signal?: AbortSignal) {
  return api<Material[]>("/materials?course_id=" + encodeURIComponent(courseId), "GET", undefined, { signal });
}

export function uploadMaterial(courseId: string, file: File) {
  const body = new FormData();
  body.append("course_id", courseId);
  body.append("file", file);
  return api<Material>("/materials", "POST", body);
}

export function processMaterial(materialId: string) {
  return api<KnowledgeJob>("/materials/" + materialId + "/process", "POST");
}

export function getKnowledgeJob(jobId: string) {
  return api<KnowledgeJob>("/knowledge/jobs/" + jobId);
}

export function listChunks(materialId: string) {
  return api<MaterialChunk[]>("/materials/" + materialId + "/chunks");
}

export function searchKnowledge(courseId: string, query: string, topK = 5) {
  return api<SearchResult[]>("/knowledge/search", "POST", { course_id: courseId, query, top_k: topK });
}
