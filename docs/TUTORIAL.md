# Alflor Studio — Tutorial passo a passo

Este guia segue os mesmos capítulos do vídeo tutorial (`Alflor-Studio-Tutorial.mp4`, ≈ 4 min 40 s).
O vídeo é gravado pela própria app e pode ser refeito a cada versão: ver [Refazer o vídeo](#refazer-o-vídeo).

## 0. Instalar

1. Descarregue **`AlflorStudio-<versão>-Setup.exe`** em [Releases](https://github.com/Alflor2022/alflor-studio/releases).
2. Duplo clique → **Instalar**. Instala só para o seu utilizador, sem administrador. Pode mudar a pasta e escolher o atalho
   no Ambiente de Trabalho.
3. O Windows pode mostrar «O Windows protegeu o computador» (o instalador não tem assinatura digital paga):
   **Mais informações › Executar mesmo assim**.
4. Desinstalar: **Definições › Aplicações › Alflor Studio › Desinstalar**. As definições e as gravações ficam guardadas.

Instalação silenciosa (vários PCs): `AlflorStudio-<versão>-Setup.exe /S [/D=pasta] [/NOSHORTCUTS] [/NORUN]`.

## 1. A interface

| Zona | O que faz |
|---|---|
| **Câmara** (topo, à esquerda) | Escolhe a câmara: PTZ USB, webcam, telemóvel (Iriun/iVCam), placa HDMI |
| **Barra de botões** | 📷 Foto · ⏱ temporizador · ● Gravar · ⏱ · ◎ Seguir · 👌 Gestos · 🟩 Chroma · ⌂ Início · 🎬 Mesa |
| **Imagem ao vivo** | Clique = centra a câmara · roda = zoom · arrastar = mover · Ctrl + clique = seguir objeto |
| **Separadores** | PTZ · Imagem · Chroma · Tracking · Captura · Travelling · Ligações · Sistema |
| **Perfil** | *Completo*, *Fotógrafo* (só foto), *Vídeo*, *Live*: esconde o que não precisa |

## 2. Controlo PTZ

- Joystick no ecrã, setas/WASD, **E/Q** zoom, comando Xbox, ou o telemóvel.
- **Clique na imagem** = a câmara centra esse ponto. **Roda do rato** = zoom.
- **Presets 1–9**: tecla 1–9 vai, Ctrl + 1–9 guarda (com miniatura). Transição suave com curva *Cinema*.
- **Início** (Home/H) volta à posição inicial. **Esc** para tudo.

## 3. Imagem e looks

- Redução de ruído, modo noite, nitidez, looks (Vivo, Quente, Frio, Cinema, Suave, P&B, Alto contraste).
- **Ajuste inteligente**: *Automático* corrige exposição e balanço de brancos conforme a luz; *Referência* iguala a cor
  a uma foto editada (como o Color Match). **Exportar look (.cube)** leva o mesmo look para o Premiere/DaVinci/Photoshop.
- **Câmara (hardware)**: brilho, contraste, balanço de brancos… e **Repor câmara** se a imagem ficar estranha
  (estas definições ficam gravadas na própria câmara).

## 4. Monitorização

Cada elemento escolhe-se para **Ecrã**, **Gravação** e **Foto**: grelha, áreas seguras, **histograma RGB com aviso de
corte**, zebras, focus peaking, caixa do tracking, timecode, data/hora, claquete, logótipo.
Atalhos: **G** grelha · **Z** zebras · **P** peaking.

## 5. Chroma key

1. Ligue **Chroma** (tecla **K**). 2. **Calibrar automaticamente** (ou **Alt + clique** no fundo = conta-gotas).
3. Fundo: cor, imagem, vídeo em ciclo, desfocado ou **transparente** (PNG com alfa / ProRes 4444 para o OBS).
Modos: *Chroma*, *Recorte por IA* (sem ecrã verde) e *Híbrido*.

## 6. Tracking e gestos

- **Ctrl + clique** num objeto: a câmara segue-o com os motores (ou em PTZ digital).
- **Seguir** (T): rosto ou pessoa com IA, com *headroom* e plano automático; recupera o alvo se o perder.
- **Gestos** (IA): 👌 OK = seguir quem fez o gesto · ✋ palma = parar · ✌ = foto (configuráveis).

## 7. Fotografia

- **Captura › Organização**: projeto, cena, take; pastas `AAAA-MM-DD\Fotos`.
- Foto já (**Espaço**) ou com temporizador (**Shift+Espaço**, 3/5/10 s…), **burst** (a mais nítida), **noite** (empilhar).
- Formatos: PNG, JPEG, TIFF, **DNG RAW** (16 bits lineares empilhados) e **DNG + JPEG**.
- **Metadados e Lightroom**: autor, direitos, cliente, palavras-chave, estrelas; cópia para a pasta de importação
  automática do Lightroom.
- Com chroma: guardar também a **máscara** e o **original**.

## 8. Guias e fantasma

**Guia de corte** (só no ecrã): 1:1, 4:5 Instagram, 9:16 Reels/TikTok, 3:2, 2.39:1, foto tipo passe 35×45.
**Fantasma da última foto**: sobreposição transparente para alinhar a seguinte (produto, antes/depois).

## 9. Revisão de fotos (Ctrl+Shift+V)

Teclas **1–5** estrelas · **P** escolher · **X** rejeitar · **U** limpar · **C** comparar · **Enter** abrir ·
**Delete** → Reciclagem. Filtros e **Copiar escolhidas para…**. As estrelas ficam no XMP (o Lightroom lê-as).

## 10. Gravação de vídeo

- **R** grava já, **Shift+R** com temporizador; **Parar após** = duração fixa.
- Codecs: H.264 (x264 ou Intel QSV), H.265, MJPEG, ProRes 4444 com transparência.
- **Gravar em LOG**: S-Log3, ProRes 422 HQ 10 bits, imagem neutra → **Exportar LUT Log→Rec709** para o DaVinci/Premiere.

## 11. Mesa de realização (Ctrl+M)

Até 8 entradas (câmaras, telemóvel, imagens, vídeos, barras). **1–8** preview · **Ctrl+1–8** programa ·
**Espaço** CUT · **Enter** AUTO · **F** FTB. Transições Mix/Dip/Wipe/Push, T-bar, PiP, cenário virtual, logótipo,
oráculo, gravação e câmara virtual do programa.

## 12. Ligações

- **OBS**: WebSocket (Ferramentas › Definições do servidor WebSocket no OBS), cenas, gravação sincronizada, painel
  `/dock` e etiquetas nas cenas (`[seguir]`, `[preset 2]`, `[cam 3]`…).
- **Câmara virtual**: a imagem processada aparece no Zoom, Teams, Meet como «OBS Virtual Camera».
- **Telemóvel**: leia o código QR (mesma rede Wi-Fi) — joystick, presets, foto, gravar, temporizadores.

## Refazer o vídeo

O vídeo é feito por três scripts em `tools/tutorial/` (precisa da câmara ligada e do código-fonte):

```powershell
powershell -ExecutionPolicy Bypass -File tools\tutorial\tts.ps1 -Roteiro tools\tutorial\roteiro.json -Saida build\tutorial\voz
.venv\Scripts\python.exe tools\tutorial\realizar.py build\tutorial          # conduz a app e grava (≈ 5 min)
.venv\Scripts\python.exe tools\tutorial\montar.py build\tutorial "Alflor-Studio-Tutorial.mp4"
```

- `roteiro.json`: o texto de cada capítulo (legenda) e, se for diferente, o que a voz diz (`fala`).
- `tts.ps1`: narração com a voz pt-PT do Windows (offline).
- `realizar.py`: abre a app em modo de teste (não muda a configuração), enquadra a cena, executa cada capítulo com um
  cursor animado e grava as janelas (render do Qt, 1600×900, 20 fps) — não ocupa o ecrã nem o teclado.
- `montar.py`: tela da marca, cartões de abertura e fecho, capítulos, legendas, voz com cadeia de estúdio e loudness
  −14 LUFS; master H.264 1080p (`--rapido` para uma pré-visualização com Intel QSV).
