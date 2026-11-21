# Como rodar o notebook no VS Code

1. Instale as extensões "Python" e "Jupyter" (da Microsoft) no VS Code.
2. Abra a pasta do projeto (File > Open Folder) com os arquivos deste ZIP dentro dela.
3. Abra o terminal integrado (Terminal > New Terminal) e crie o ambiente virtual:

   python -m venv .venv

4. Ative o ambiente, conforme o seu sistema:

   - Windows (PowerShell):
     .venv\Scripts\Activate.ps1
     Se o PowerShell bloquear o script, rode antes:
     Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
   - Windows (Prompt de Comando):
     .venv\Scripts\activate.bat
   - macOS / Linux:
     source .venv/bin/activate

5. Instale as dependências (versões já testadas):

   pip install -r requirements.txt

6. Abra o arquivo ai_edge_projeto1_inicio.ipynb, clique em "Select Kernel" no
   canto superior direito e escolha o ambiente .venv.
7. Rode tudo (botão "Run All"). A primeira execução baixa os dados do Inside
   Airbnb uma única vez para a pasta data/; as próximas usam o arquivo local.

Observações:
- A pasta data/ fica fora do GitHub (já está no .gitignore), conforme a política
  do Inside Airbnb: os dados não devem ser republicados, só o código.
- Se "python" não for reconhecido no Windows, tente "py" no passo 3.
