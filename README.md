# coletor-tick

Agendador gratuito (GitHub Actions) que chama o endpoint `POST /api/collector/tick` do DOU Coletor em intervalos curtos.
Cada chamada faz uma parte limitada da coleta e salva o progresso; a próxima continua de onde parou.

- Workflow: `.github/workflows/coletor-tick.yml`
- Secrets necessários (Settings › Secrets and variables › Actions): `COLETOR_URL`, `COLETOR_TICK_TOKEN`
- Nenhum código ou dado do Coletor fica neste repositório.
- O GitHub pausa agendamentos de repositório público após 60 dias sem atividade: faça um commit por mês ou reative na aba Actions.
