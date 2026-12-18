# Third-party components

| Component | Use | Licence |
|---|---|---|
| faster-whisper (SYSTRAN) | speech recognition runtime | MIT |
| Whisper models (OpenAI), CTranslate2 conversions by SYSTRAN | speech recognition weights | MIT |
| CTranslate2 | fast inference for T5 and Whisper | MIT |
| T5-small (Google) | base weights fine-tuned into the Phraser | Apache 2.0 |
| sherpa-onnx (k2-fsa) | runs the noise filter and voice recognition | Apache 2.0 |
| GTCRN (Xiaobin Rong) | noise filter weights | MIT |
| WeSpeaker | speaker recognition weights | code Apache 2.0; weights follow the VoxCeleb terms (CC BY 4.0). Check before selling |
| Conv-TasNet, torchaudio Libri2Mix pipeline | separates overlapping voices | BSD-2-Clause code; trained on LibriSpeech (CC BY 4.0). Check the weight terms before selling |
| Inter (Rasmus Andersson) | interface font | SIL Open Font License 1.1 (see app/ui/fonts/Inter-LICENSE.txt) |
| pywebview, pystray, sounddevice, Pillow | desktop shell, tray, microphone | BSD, LGPLv3 (pystray, dynamic use), MIT, HPND |


Training text: templates and a grammar written for this project, plus a few hundred sentences harvested from locally installed open-source documentation. No scraped web corpus.
