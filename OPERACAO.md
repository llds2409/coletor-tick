# Agendador Coletor DOU

O workflow `coletor-tick.yml` permanece no GitHub Actions público, em runner padrão, sem nova infraestrutura. O agendamento usa UTC e evita o início da hora: 05h32–09h52 BRT a cada 10 min; 10h07–19h47 a cada 20 min; última chamada 20h07. São 58 gatilhos nominais por dia, em vez de 60 que incluíam 20h20 e 20h40.

O cliente guarda a janela 05h30–20h15 BRT e não chama o Coletor fora dela, mesmo se o provedor entregar um evento atrasado. Não faz replay imediato de POST com resultado incerto; a chamada seguinte utiliza o bloqueio e progresso do Coletor. Os secrets de produção só são usados na branch `main`.

Estados no resumo: `finished_work` (ambos os passos terminaram), `progress`, `idle_or_wait`, `busy`, `source_wait`, `degraded`, `needs_operator`, `http_error`, `invalid_contract`, `transport_or_config_error`, `outside_window`. Estados degradados e erros falham o workflow; espera e lock geram aviso. Não despeja corpos de erro nem dados de credenciais em um repositório público. Relacionar o ID da execução do GitHub, horário BRT, HTTP e IDs de execução do Coletor.

O monitor de cadência consulta somente os metadados públicos dos runs agendados; sinaliza ausência de início válido nos últimos 45 minutos e informa a quantidade do dia. Não chama o Coletor. O monitor usa o mesmo GitHub Actions e **não prova que o próprio provedor está disponível**. Atrasos e descartes continuam possíveis; se não houver disparos suficientes, será necessário um observador independente ou outra opção de agendamento já disponível, sem contratação automática.

## Homologação e acompanhamento

`python3 -m unittest discover -s scripts -p 'test_*.py' -v` — testes isolados sem credenciais nem chamadas à produção.

Depois do merge: observar três dias completos, comparar o histórico com 58 gatilhos nominais/dia, horários, maior intervalo (meta <=45 min), HTTP e resultado de negócio. Meta inicial: pelo menos 90% dentro da janela, sem falsos verdes de estados degradados. Não declarar frequência normalizada com apenas uma execução. Verificar o status das fontes à parte: falha de acesso não significa que não houve publicação.

Rollback: reverter esta PR se houver regressão no cliente/agendador; não alterar a autenticação, a configuração do Replit ou os mecanismos de idempotência do servidor.
