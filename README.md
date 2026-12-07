# StudyTok — wersja webowa

Aplikacja przeglądarkowa: PDF/PPTX → 10 mini-lekcji → edycja tekstu → lektor → pionowe MP4.

## Publikacja pod własnym linkiem (Streamlit Community Cloud)

1. Utwórz konto na GitHub i repozytorium o nazwie `studytok`.
2. Wgraj do repozytorium wszystkie pliki z tego folderu (łącznie z `.streamlit/config.toml`).
3. Wejdź na https://share.streamlit.io/ i wybierz **Create app**.
4. Wybierz repozytorium, branch `main`, plik `app.py`.
5. W ustawieniach aplikacji → **Secrets** dodaj:
   `OPENAI_API_KEY = "twój_klucz_api"`
   Opcjonalnie: `OPENAI_MODEL = "gpt-4o-mini"`
6. Kliknij Deploy. Hosting wygeneruje publiczny adres `https://....streamlit.app`.

## Ważne
- To jest MVP. Każdy film generujesz przyciskiem osobno.
- Generowanie treści i lektora wymaga klucza API OpenAI; korzystanie z API może być płatne.
- FFmpeg jest instalowany przez `packages.txt`.
- W tej wersji wideo ma prostą animowaną/tekstową planszę, nie pełną animację ilustracyjną.
- Pliki i wygenerowane filmy są przechowywane w przestrzeni aplikacji; przy restartach hostingu mogą zniknąć. Do wersji produkcyjnej należy dodać trwały magazyn plików i kolejkę zadań.
- Nie wrzucaj danych wrażliwych ani materiałów, do których nie masz praw.
