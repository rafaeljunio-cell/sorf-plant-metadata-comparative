import React from 'react';
import { ArticleInfo, SorfRecord } from '../types/sorf';
import { BookOpen, Layers, ExternalLink, Dna } from 'lucide-react';

interface AboutPageProps {
  articles: ArticleInfo[];
  manualData: SorfRecord[];
  iaData: SorfRecord[];
}

export const AboutPage: React.FC<AboutPageProps> = ({ articles, manualData, iaData }) => {
  const count = (data: SorfRecord[], art: string) => data.filter((r) => r.artigo === art).length;
  const fmt = (n: number) => n.toLocaleString('pt-BR');

  return (
    <div className="max-w-5xl mx-auto space-y-8 pb-12">
      
      {/* Hero / Apresentação */}
      <div className="bg-white p-8 rounded-2xl border border-slate-200 shadow-xs">
        <div className="flex items-center gap-3 text-emerald-700 font-bold text-xs uppercase tracking-wider mb-2">
          <Dna className="w-4 h-4" />
          <span>Projeto de Pesquisa Científica</span>
        </div>
        <h2 className="text-2xl font-bold text-slate-900 tracking-tight mb-3">
          Validação e Anotação Comparativa de sORFs em Plantas: Extração Manual vs Inteligência Artificial
        </h2>
        <p className="text-slate-600 leading-relaxed text-sm">
          Este portal foi desenvolvido como ferramenta analítica e visual para comparar rigorosamente
          a extração de metadados biológicos de pequenos quadros de leitura aberta (sORFs) realizada por
          especialistas humanos (anotação manual) contra pipelines automatizados baseados em modelos de linguagem
          e Inteligência Artificial (LLMs).
        </p>
      </div>

      {/* Protocolo em Duas Fases (Prompt 7) */}
      <div className="bg-white p-8 rounded-2xl border border-slate-200 shadow-xs space-y-6">
        <div className="pb-3 border-b border-slate-100">
          <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
            <Layers className="w-5 h-5 text-emerald-600" />
            Protocolo Metodológico em Duas Fases
          </h3>
          <p className="text-xs text-slate-500">
            Fluxo experimental estruturado para garantir reprodutibilidade e neutralidade científica
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          
          {/* Fase 1 */}
          <div className="p-5 rounded-xl border border-blue-200 bg-blue-50/50 space-y-3">
            <div className="flex items-center gap-2 text-blue-800 font-bold text-sm">
              <span className="w-6 h-6 rounded-full bg-blue-600 text-white flex items-center justify-center text-xs">1</span>
              <span>Fase 1: Extração e Curadoria Manual</span>
            </div>
            <p className="text-xs text-slate-600 leading-relaxed">
              Curadores leram os artigos científicos e seus materiais suplementares e preencheram os 32 campos
              do modelo de curadoria (identificação, coordenadas, sequências, evidência e contexto biológico de cada sORF).
            </p>
            <ul className="text-xs text-slate-600 space-y-1.5 list-disc list-inside">
              <li>Coordenadas do ORF (Chr, Start_orf, End_orf, Strand) e transcrito de origem</li>
              <li>Sequências de nucleotídeos e aminoácidos</li>
              <li>Evidências de tradução (Ribo-seq, espectrometria de massas)</li>
            </ul>
          </div>

          {/* Fase 2 */}
          <div className="p-5 rounded-xl border border-orange-200 bg-orange-50/50 space-y-3">
            <div className="flex items-center gap-2 text-orange-800 font-bold text-sm">
              <span className="w-6 h-6 rounded-full bg-orange-600 text-white flex items-center justify-center text-xs">2</span>
              <span>Fase 2: Extração por Inteligência Artificial</span>
            </div>
            <p className="text-xs text-slate-600 leading-relaxed">
              Pipeline estruturado com prompts especializados alimentado pelos PDFs e tabelas suplementares
              para extrair os mesmos 32 campos do modelo de curadoria em formato tabular.
            </p>
            <ul className="text-xs text-slate-600 space-y-1.5 list-disc list-inside">
              <li>Extração semântica e estruturação em JSON/CSV</li>
              <li>Mesmo modelo de colunas da curadoria manual</li>
              <li>Comparação campo a campo com a curadoria manual neste portal</li>
            </ul>
          </div>

        </div>

        {/* A Chave de Pareamento */}
        <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-700 space-y-2">
          <span className="font-bold text-slate-800 block">Estratégia de Pareamento (Coluna Chave):</span>
          <p>
            Cada sORF é pareado entre os dois braços pelo identificador que o próprio artigo atribui a ele:
          </p>
          <div className="p-2.5 bg-slate-900 text-emerald-400 font-mono text-xs rounded-lg">
            chave = artigo + "|" + original_orf_id
          </div>
          <p className="text-slate-500 italic">
            Sem <code className="font-mono">original_orf_id</code>, a chave usa transcrito + Start_orf + End_orf.
            O artigo é reconhecido pela espécie da planilha. Os campos <code className="font-mono">orf_type</code> e{' '}
            <code className="font-mono">evidence</code> são versões padronizadas de <code className="font-mono">original_orf_type</code>{' '}
            e <code className="font-mono">evidence_per_orf</code>, para servirem de filtro; os valores originais continuam disponíveis.
          </p>
          <p className="text-slate-500 italic">
            No modo Comparar, um par é marcado como divergente quando os dois braços preencheram o mesmo campo
            do ORF com valores diferentes (tipo, cromossomo, fita, coordenadas, transcrito, gene, tamanhos, códon
            de início, sequências, evidência e tecido). Campo vazio de um lado aparece como "preenchido só de um lado"
            na ficha, e campos descritivos do estudo (condição, fonte de dados, métodos) não marcam divergência.
          </p>
          <p className="text-slate-500 italic">
            Atenção às coordenadas: na curadoria manual, Start_orf aparece em contagem a partir de 0, e na IA a partir de 1
            (ver coord_system). Por isso muitos Start_orf diferem em exatamente 1 posição.
          </p>
        </div>

      </div>

      {/* Artigos presentes nos dados */}
      <div className="bg-white p-8 rounded-2xl border border-slate-200 shadow-xs space-y-4">
        <div className="pb-3 border-b border-slate-100">
          <h3 className="text-lg font-bold text-slate-900 flex items-center gap-2">
            <BookOpen className="w-5 h-5 text-emerald-600" />
            Artigos Analisados
          </h3>
          <p className="text-xs text-slate-500">
            Número de sORFs registrados em cada braço da curadoria
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {articles.map((art) => (
            <div key={art.artigo} className="p-4 rounded-xl border border-slate-200 hover:border-emerald-300 transition-colors bg-slate-50/40 space-y-2">
              <h4 className="text-sm font-bold italic text-slate-800">{art.especie || art.artigo}</h4>
              <div className="flex items-center gap-4 text-xs">
                <span className="text-blue-700 font-semibold">Manual: {fmt(count(manualData, art.artigo))}</span>
                <span className="text-orange-700 font-semibold">IA: {fmt(count(iaData, art.artigo))}</span>
              </div>
              {art.doi && (
                <div className="pt-2 border-t border-slate-200/60">
                  <a
                    href={`https://doi.org/${art.doi}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-blue-600 hover:text-blue-800 inline-flex items-center gap-1 font-semibold text-[11px]"
                  >
                    <span>{art.doi}</span>
                    <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Créditos e Equipe (Prompt 7) */}
      <div className="bg-white p-6 rounded-2xl border border-slate-200 shadow-xs flex flex-col sm:flex-row items-center justify-between gap-4">
        <div>
          <h4 className="text-sm font-bold text-slate-900">Equipe de Desenvolvimento e Pesquisa</h4>
          <p className="text-xs text-slate-600 mt-0.5">
            <strong>Rafael Junio Alves</strong> · Universidade Tecnológica Federal do Paraná (UTFPR)
          </p>
          <p className="text-xs text-slate-400 mt-0.5">
            Bioinformática & Engenharia de Software Aplicada à Genômica Vegetal
          </p>
        </div>
        <div className="text-right">
          <span className="inline-block px-3 py-1 rounded-full text-xs font-semibold bg-slate-100 text-slate-700">
            Versão 1.0.0 (Produção)
          </span>
        </div>
      </div>

    </div>
  );
};
