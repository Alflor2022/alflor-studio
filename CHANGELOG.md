# Histórico de versões

## 0.3.2 — 2026-11-28
- **Início ajustável** por câmara: Shift+clique em «Início», duplo clique no joystick para ir ao início e clique direito
  para o definir, duplo clique num preset para o tornar o início; também na Mesa. Testado na câmara real (desvio 0,1 px).
- **Pastas escolhidas pelo operador** para fotos e vídeos («Pasta das fotos/dos vídeos», com ou sem subpastas por data);
  usadas pela gravação, pela Revisão e pelos botões «Abrir».
- **OBS**: religar já não deixa ligações WebSocket abertas no OBS (cada religação acumulava uma; agora ficam sempre 2).
## 0.3.1 — 2026-11-28
**Instalador e tutorial**
- **`AlflorStudio-0.3.1-Setup.exe`**: instalador gráfico (escolher pasta, atalhos, abrir no fim), por utilizador, sem
  administrador; desinstala pelas Definições do Windows; modo silencioso `/S [/D=pasta] [/NOSHORTCUTS] [/NORUN]`.
- **Vídeo tutorial** passo a passo (12 capítulos, narração pt-PT, legendas) e guia escrito em `docs/TUTORIAL.md`;
  scripts para o refazer em `tools/tutorial/`.

**Correções do teste completo**
- Crash no chroma Híbrido/IA (a máscara da IA era lida depois de libertada pelo MediaPipe).
- Crash ao trocar de resolução depressa (duas aberturas DirectShow em paralelo).
- A câmara ocupada por outra app no arranque deixava a app sem imagem: agora tenta 5 vezes.
- Balanço de brancos a 15 000 K ao desligar o «Auto»; o ↺ tirava a câmara do automático sem o mostrar;
  novo botão **Repor câmara (automático + padrões)**.
- O desinstalador apaga a pasta onde a app está instalada (antes, só a pasta por omissão).
- O Log escolhe-se só na caixa «Gravar em LOG».

## 0.3.0 — 2026-11-28
- Gravação **Log** (S-Log3, ProRes 422 HQ 10 bits) com imagem neutra e LUT Log→Rec709.
- Foto **RAW DNG** (16 bits lineares, frames empilhados) e DNG + JPEG.
- Perfil sRGB, EXIF e XMP em todas as fotos (autor, direitos, cliente, palavras-chave, estrelas).
- **Revisão de fotos** (Ctrl+Shift+V), pasta de importação do Lightroom, máscara e original do chroma.
- Exportar o look em LUT `.cube`; histograma RGB com aviso de corte; guias de corte; fantasma da última foto.
- **Perfis da interface**: Completo, Fotógrafo, Vídeo, Live.
- Gravação a 25/25 fps (corrigida a disputa do GIL que baixava a captura para 8–15 fps).

## 0.2.0 — 2026-11-28
- Tracking com IA (MediaPipe) com identidade e recuperação do alvo; gestos (👌 ✋ ✌).
- Chroma key acelerado pela GPU, modos IA e Híbrido, fundo transparente (ProRes 4444).
- Mesa de realização multi-câmara; painel e gatilhos de cena do OBS.
- Temporizadores de foto e gravação; ajuste inteligente (automático e referência).
- Elementos por destino (ecrã / gravação / foto); executável e instalador em zip.

## 0.1.x — 2026-11-27
- 0.1.0: ponte DirectShow, PTZ por teclado/rato/joystick/Xbox/telemóvel, presets, travellings, tracking clássico,
  foto/vídeo, OBS, câmara virtual, atualização automática.
- 0.1.1: nome «Alflor Studio» e migração de definições. 0.1.2: correções da demo ao vivo.
