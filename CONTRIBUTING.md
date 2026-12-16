# Contributing / Contribuindo

Thanks for helping! / Obrigado por ajudar!

## Setup

```bash
git clone https://github.com/PDS23/consulta-sicar-pa.git
cd consulta-sicar-pa
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pytest
streamlit run app.py
```

## Guidelines / Diretrizes

- Keep `app.py` thin: API logic belongs in `sicar_pa/`, with unit tests in `tests/`.
  Mantenha o `app.py` fino: a lógica fica em `sicar_pa/`, com testes em `tests/`.
- Tests must not hit the real portal — mock HTTP calls (see `tests/test_client.py`).
  Os testes não podem chamar o portal real — use mocks.
- If an endpoint or payload changes, update [`docs/api_reference.md`](docs/api_reference.md).
  Se um endpoint mudar, atualize a referência da API.
- Never commit tokens, cookies or real CPF/CNPJ — see [SECURITY.md](SECURITY.md).
  Nunca faça commit de tokens, cookies ou CPF/CNPJ reais.
- Open a pull request against `main`; CI runs the test suite on Python 3.11–3.13.
  Abra o pull request contra a `main`; o CI roda os testes no Python 3.11–3.13.
