begin;
update public.anp_price_observations
set source_url = 'https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/arquivos-precos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas'
where source_url = 'https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas';
select json_build_object('correct_source',(select count(*) from public.anp_price_observations where source_url='https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/arquivos-precos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas'),'total',(select count(*) from public.anp_price_observations))::text;
commit;
