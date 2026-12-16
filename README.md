# Rabisco Notas

Bloco de notas leve para Windows, com Markdown, tabelas CSV e notas adesivas na área de trabalho.

## O que ele faz

- **Notas (texto)**: como o Bloco de Notas, com abas. A barra formata de verdade (negrito, listas, tabela, imagem colada).
- **Arquivos de configuração e código** (`.cfg`, `.ini`, `.json`, `.xml`, `.yaml`, `.py`, `.sql`…): cores por tipo, números de linha, comentar linhas com `Ctrl+/`.
- **Editar > Linha**: apagar, mover, duplicar, selecionar, recuar. `Ctrl+C`/`Ctrl+X` sem seleção copiam ou recortam a linha inteira. Fecha parênteses e aspas sozinho (dá para desligar).
- **Exibir > Mudanças não salvas** (`Ctrl+Alt+D`): mostra ao lado o que mudou desde o último salvar, em verde e vermelho.
- **Exibir > Pasta ao lado** (`Ctrl+Alt+B`): árvore com os arquivos de uma pasta; clique duas vezes para abrir.
- **Arquivo > Segundo plano e Windows**: nunca, só quando houver notas adesivas, ou sempre (só fecha em Sair).
- **Markdown (.md)**: a barra escreve `**`, `#`, `-`… e o botão **Visualizar** mostra o resultado ao lado, com as cores do GitHub (inclusive código colorido por linguagem). Imagens locais e da internet.
- **CSV**: abre como tabela editável.
- **Notas adesivas**: notas soltas na área de trabalho, como no Windows 7.
  - Ficam na área de trabalho (atrás das janelas e visíveis no Win+D); 📌 deixa na frente de tudo.
  - Mostram o Markdown formatado; clique para editar o texto.
  - ✏️ abre a nota numa aba do Rabisco, ligada à nota.
  - Painel **Gerenciar notas** (Ctrl+Alt+G) com todas as notas desenhadas.
  - Ícone perto do relógio para mostrar / ocultar todas.

## Instalar

Baixe o `RabiscoNotas-Setup.exe` em **Releases** e rode. Não precisa de administrador.
No instalador dá para escolher: atalho na área de trabalho, aparecer em "Abrir com" para `.md`, `.txt` e `.csv`, e abrir as notas junto com o Windows.

Para abrir os `.md` sempre nele: botão direito num `.md` > **Abrir com** > **Escolher outro aplicativo** > **Rabisco Notas** > **Sempre**.

## Rodar pelo código

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\pythonw rabisco.pyw
```

## Gerar o .exe e o instalador

Precisa do [Inno Setup 6](https://jrsoftware.org/isinfo.php) para o instalador (`winget install JRSoftware.InnoSetup`).

```
.venv\Scripts\pip install pyinstaller
.venv\Scripts\python gerar_exe.py
```

Saída: `dist\RabiscoNotas\RabiscoNotas.exe` e `instalador\RabiscoNotas-Setup.exe`.
Gere com memória livre no PC: com a RAM quase cheia o PyInstaller pode criar um .exe quebrado.

## Ícones

`python gerar_icones.py` desenha os ícones em `icons\`: o do programa e um para cada tipo de arquivo
(`md.ico`, `txt.ico`, `cfg.ico`, `csv.ico`). `icons\previa.png` mostra todos lado a lado.
O `gerar_exe.py` já roda esse passo.

## Onde ficam os dados

- Notas adesivas: `%APPDATA%\Rabisco\notas.json`
- Imagens coladas antes de salvar: `%LOCALAPPDATA%\Rabisco\rascunhos`
