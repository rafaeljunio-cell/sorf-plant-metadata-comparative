import { SorfRecord, AlignedComparisonRow, FieldAgreement, ArticleAgreement, ArticleInfo } from '../types/sorf';

// Colunas de controle que não entram na comparação campo a campo
// (quem preencheu, valores brutos guardados só para auditoria e a própria chave).
export const NON_COMPARED_COLUMNS = new Set(['chave', 'artigo', 'Responsável', 'species_planilha', 'DOI_planilha']);

export function isComparableColumn(col: string): boolean {
  return !NON_COMPARED_COLUMNS.has(col);
}

// Normaliza strings para comparação justa (ignora maiúsculas/minúsculas, espaços extras,
// NA vs vazio e o "*" de códon de parada no fim das sequências de aminoácidos)
export function normalizeValue(val: any): string {
  if (val === null || val === undefined) return '';
  let s = String(val).trim();
  if (s === '' || s.toUpperCase() === 'NA' || s.toUpperCase() === 'N/A' || s.toLowerCase() === 'null') {
    return '';
  }
  s = s.replace(/\s+/g, ' ').replace(/\*+$/, '');
  return s.toLowerCase();
}

export function isEmptyValue(val: any): boolean {
  return normalizeValue(val) === '';
}

// Dados do próprio ORF usados para marcar divergência no modo Comparar.
// Campos descritivos do estudo (condition, data_source, original_evidence, versão do genoma...)
// são texto livre e quase sempre redigidos de outro jeito; eles continuam na ficha e no gráfico
// de concordância, mas não marcam o par como divergente.
export const CORE_COMPARE_COLUMNS = [
  'orf_type', 'Chr', 'Strand', 'Start_orf', 'End_orf', 'transcript_id', 'gene_id', 'gene_name',
  'aa_lenght', 'orf_lenght', 'start_codon', 'aa_orf_sequence', 'nt_orf_sequence', 'evidence', 'tissue',
];

// tissue é o tecido padronizado (leaf, seedling...) gerado pelo script de importação.
// Se os CSVs forem antigos e não tiverem essa coluna, compara o texto original.
function coreColumns(allColumns: string[]): string[] {
  const cols = CORE_COMPARE_COLUMNS.filter((c) => allColumns.includes(c));
  if (!allColumns.includes('tissue') && allColumns.includes('tissue_or_cell')) cols.push('tissue_or_cell');
  return cols;
}

// Colunas que dependem do sistema de coordenadas (genoma x transcrito, base 0 x base 1,
// com ou sem stop). Em artigos marcados com compara_coordenadas = nao em artigos.csv,
// Manual e IA usaram sistemas diferentes, então essas colunas não entram na comparação.
export const COORD_COLUMNS = new Set(['Start_orf', 'End_orf', 'orf_lenght', 'Start_gene', 'End_gene', 'Start', 'End']);

export function articlesWithDifferentCoords(articles: ArticleInfo[] = []): Set<string> {
  const no = new Set(['nao', 'não', 'no', 'false', '0']);
  return new Set(
    articles
      .filter((a) => no.has(String(a.compara_coordenadas || '').trim().toLowerCase()))
      .map((a) => a.artigo)
  );
}

function skipField(row: AlignedComparisonRow, col: string): boolean {
  return !!row.coordSystemDiffers && COORD_COLUMNS.has(col);
}

// Conflito = os dois lados preencheram e os valores diferem.
// Campo vazio de um lado é lacuna de preenchimento, não divergência.
export function isConflict(a: any, b: any): boolean {
  return !isEmptyValue(a) && !isEmptyValue(b) && !areValuesEqual(a, b);
}

export function areValuesEqual(val1: any, val2: any): boolean {
  return normalizeValue(val1) === normalizeValue(val2);
}

// Gera a chave canônica se não estiver presente
export function getRecordKey(rec: SorfRecord): string {
  if (rec.chave && String(rec.chave).trim() !== '') {
    return String(rec.chave).trim();
  }
  const artigo = String(rec.artigo || 'sem_artigo').trim();
  const chr = String(rec.Chr || '').trim();
  const start = String(rec.Start || '').trim();
  const end = String(rec.End || '').trim();
  const strand = String(rec.Strand || '').trim();
  
  if (chr && start && end && strand) {
    return `${artigo}_${chr}_${start}_${end}_${strand}`;
  }
  if (rec.original_orf_id && String(rec.original_orf_id).trim() !== '') {
    return `${artigo}_${String(rec.original_orf_id).trim()}`;
  }
  return `${artigo}_${rec.orf_id || rec.original_orf_name || rec.original_sequence || 'sem_id'}`;
}

export function alignComparisonRecords(
  manualList: SorfRecord[],
  iaList: SorfRecord[],
  allColumns: string[],
  articles: ArticleInfo[] = []
): AlignedComparisonRow[] {
  const diffCoords = articlesWithDifferentCoords(articles);
  const manualMap = new Map<string, SorfRecord>();
  const iaMap = new Map<string, SorfRecord>();

  manualList.forEach((r) => {
    const key = getRecordKey(r);
    manualMap.set(key, r);
  });

  iaList.forEach((r) => {
    const key = getRecordKey(r);
    iaMap.set(key, r);
  });

  const allKeys = Array.from(new Set([...manualMap.keys(), ...iaMap.keys()]));
  
  // Colunas que serão inspecionadas quanto a divergências
  const compareCols = coreColumns(allColumns);

  const rows: AlignedComparisonRow[] = allKeys.map((key) => {
    const manual = manualMap.get(key);
    const ia = iaMap.get(key);
    const artigo = manual?.artigo || ia?.artigo || 'sem_artigo';

    const coordSystemDiffers = diffCoords.has(artigo);

    if (manual && ia) {
      const divergentFields: string[] = [];
      for (const col of compareCols) {
        if (coordSystemDiffers && COORD_COLUMNS.has(col)) continue;
        if (isConflict(manual[col], ia[col])) {
          divergentFields.push(col);
        }
      }
      return {
        chave: key,
        artigo,
        status: 'both',
        manualRecord: manual,
        iaRecord: ia,
        divergentFields,
        hasDivergence: divergentFields.length > 0,
        coordSystemDiffers,
      };
    } else if (manual && !ia) {
      return {
        chave: key,
        artigo,
        status: 'manual_only',
        manualRecord: manual,
        divergentFields: [],
        hasDivergence: false,
      };
    } else {
      return {
        chave: key,
        artigo,
        status: 'ia_only',
        iaRecord: ia,
        divergentFields: [],
        hasDivergence: false,
      };
    }
  });

  // Ordenar alfabeticamente por artigo e chave
  return rows.sort((a, b) => a.chave.localeCompare(b.chave));
}

export function calculateFieldAgreements(
  alignedRows: AlignedComparisonRow[],
  columns: string[]
): FieldAgreement[] {
  const commonRows = alignedRows.filter((r) => r.status === 'both');
  if (commonRows.length === 0) return [];

  const compareCols = columns.filter(isComparableColumn);

  // Só conta os pares em que pelo menos um dos braços preencheu o campo;
  // campos vazios nos dois lados não inflam a concordância.
  const results: FieldAgreement[] = [];
  compareCols.forEach((col) => {
    let concordantCount = 0;
    let totalCompared = 0;
    commonRows.forEach((row) => {
      if (skipField(row, col)) return;
      const a = row.manualRecord?.[col];
      const b = row.iaRecord?.[col];
      if (isEmptyValue(a) && isEmptyValue(b)) return;
      totalCompared++;
      if (areValuesEqual(a, b)) concordantCount++;
    });
    if (totalCompared === 0) return;
    results.push({
      field: col,
      label: col.replace(/_/g, ' '),
      totalCompared,
      concordantCount,
      percentage: Number(((concordantCount / totalCompared) * 100).toFixed(1)),
    });
  });

  // Ordena do menor acordo para o maior
  return results.sort((a, b) => a.percentage - b.percentage);
}

export function calculateArticleAgreements(alignedRows: AlignedComparisonRow[]): ArticleAgreement[] {
  const articles = Array.from(new Set(alignedRows.map((r) => r.artigo))).sort();

  return articles.map((art) => {
    const artRows = alignedRows.filter((r) => r.artigo === art);
    const inBoth = artRows.filter((r) => r.status === 'both');
    const manualOnly = artRows.filter((r) => r.status === 'manual_only').length;
    const iaOnly = artRows.filter((r) => r.status === 'ia_only').length;

    let totalFieldsCompared = 0;
    let totalFieldsAgreed = 0;

    inBoth.forEach((row) => {
      if (row.manualRecord && row.iaRecord) {
        const keys = Object.keys(row.manualRecord).filter(isComparableColumn);
        keys.forEach((k) => {
          if (skipField(row, k)) return;
          const a = row.manualRecord?.[k];
          const b = row.iaRecord?.[k];
          if (isEmptyValue(a) && isEmptyValue(b)) return;
          totalFieldsCompared++;
          if (areValuesEqual(a, b)) {
            totalFieldsAgreed++;
          }
        });
      }
    });

    const overallAgreementPct = totalFieldsCompared > 0
      ? Number(((totalFieldsAgreed / totalFieldsCompared) * 100).toFixed(1))
      : 0;

    return {
      artigo: art,
      totalChaves: artRows.length,
      inBoth: inBoth.length,
      manualOnly,
      iaOnly,
      overallAgreementPct,
    };
  });
}
