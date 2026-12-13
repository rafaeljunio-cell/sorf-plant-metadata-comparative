export interface SorfRecord {
  // Controle (gerados por scripts/generate_keys.py)
  chave: string;
  artigo: string;
  orf_type?: string; // tipo padronizado a partir de original_orf_type
  evidence?: string; // Ribo-seq, MS ou Ribo-seq + MS

  // Colunas do modelo de curadoria
  species?: string;
  original_genome_version?: string;
  coord_system?: string;
  original_evidence?: string;
  functional_information?: string;
  data_source?: string;
  DOI?: string;
  condition?: string;
  original_orf_id?: string;
  original_orf_name?: string;
  original_orf_type?: string;
  Chr?: string;
  Start_gene?: string;
  End_gene?: string;
  Strand?: string;
  transcript_id?: string;
  gene_id?: string;
  gene_name?: string;
  gene_lenght?: string;
  aa_orf_sequence?: string;
  aa_lenght?: string;
  nt_orf_sequence?: string;
  Start_orf?: string;
  End_orf?: string;
  start_codon?: string;
  orf_lenght?: string;
  tissue_or_cell?: string;
  evidence_per_orf?: string;
  associated_peptide_id?: string;
  signal_peptide?: string;
  conservation?: string;

  // Permitir acesso dinâmico por chave
  [key: string]: string | number | undefined;
}

export interface ArticleInfo {
  artigo: string;
  especie: string;
  doi: string;
  compara_coordenadas?: string; // 'nao' quando Manual e IA usam sistemas de coordenadas diferentes
}

export type SourceType = 'manual' | 'ia' | 'comparar';

export type ComparisonStatus = 'both' | 'manual_only' | 'ia_only';

export interface AlignedComparisonRow {
  chave: string;
  artigo: string;
  status: ComparisonStatus;
  manualRecord?: SorfRecord;
  iaRecord?: SorfRecord;
  divergentFields: string[]; // Lista de colunas que diferem
  hasDivergence: boolean;
  coordSystemDiffers?: boolean; // coordenadas não comparadas (sistemas diferentes no artigo)
}

export interface MetricRecord {
  artigo: string;
  braco: 'manual' | 'ia';
  tempo_min: number;
  campos_preenchidos: number;
  acerto_juiz: number;
}

export interface FieldAgreement {
  field: string;
  label: string;
  totalCompared: number;
  concordantCount: number;
  percentage: number;
}

export interface ArticleAgreement {
  artigo: string;
  totalChaves: number;
  inBoth: number;
  manualOnly: number;
  iaOnly: number;
  overallAgreementPct: number;
}
