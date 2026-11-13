-- Execute no SQL Editor do projeto depois das sessões do piloto.
-- A latência registrada mede embedding + recuperação híbrida + geração.
select
  c.name as mesa,
  count(h.id) as consultas,
  round((percentile_cont(0.50) within group (order by h.latency_ms))::numeric, 0) as p50_ms,
  round((percentile_cont(0.95) within group (order by h.latency_ms))::numeric, 0) as p95_ms,
  count(*) filter (where h.is_not_found) as nao_encontradas,
  count(*) filter (where h.citation_validation_failed) as falhas_validacao_citacao
from public.search_history h
join public.campaigns c on c.id = h.campaign_id
where h.created_at >= now() - interval '14 days'
group by c.id, c.name
order by c.name;

-- Utilidade avaliada pelos membros.
select
  c.name as mesa,
  count(*) as avaliacoes,
  count(*) filter (where f.helpful) as uteis,
  round(100.0 * count(*) filter (where f.helpful) / nullif(count(*), 0), 1) as percentual_uteis
from public.answer_feedback f
join public.search_history h on h.id = f.search_history_id
join public.campaigns c on c.id = h.campaign_id
where f.created_at >= now() - interval '14 days'
group by c.id, c.name
order by c.name;

-- Tempos de preparação, por arquivo. Registros failed guardam a etapa que falhou.
select
  c.name as mesa,
  d.file_name,
  d.status,
  d.processing_ms,
  d.indexing_ms,
  d.error_message
from public.documents d
join public.campaigns c on c.id = d.campaign_id
where d.created_at >= now() - interval '14 days'
order by c.name, d.created_at desc;
