# Sistema de Demandas TechOps

Sistema interno para abertura e acompanhamento de demandas, com perfis de usuário e administrador.

## Funcionalidades

- Cadastro e login com nome do funcionário.
- Usuário comum pode:
  - Abrir demanda com categoria, subcategoria, descrição, urgência e prazo desejado.
  - Acompanhar todas as suas demandas e status.
- Administrador pode:
  - Visualizar dashboard com todas as demandas.
  - Atualizar status da demanda: Aberto, Em execução, Impedido, Cancelado, Concluído.
  - Escrever resposta administrativa para cada demanda.
  - Visualizar dashboard do Power BI embutido.

## Como rodar

1. Criar ambiente virtual (opcional):
   - Windows PowerShell:
     - `python -m venv .venv`
     - `.venv\Scripts\Activate.ps1`
2. Instalar dependências:
   - `pip install -r requirements.txt`
3. (Opcional) Definir variáveis:
   - `SECRET_KEY`
   - `ADMIN_EMAIL` (padrao: `admin@fs.local`)
   - `ADMIN_PASSWORD` (padrao: `admin123`)
   - `POWERBI_EMBED_URL` (URL de embed do dashboard)
   - `GOOGLE_SHEET_URL` (URL publica da planilha, inclusive formato `pubhtml`)
   - `GOOGLE_SHEET_CSV_URL` (URL CSV publica do Google Sheets para alimentar o painel admin)
4. Rodar a aplicação:
   - `python app.py`
5. Abrir no navegador:
   - [http://127.0.0.1:5000](http://127.0.0.1:5000)

## Credenciais iniciais admin

- Email: `admin@fs.local`
- Senha: `admin123`

> Altere as credenciais via variáveis de ambiente em produção.
