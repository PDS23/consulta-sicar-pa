# Security Policy / Política de segurança

## Credentials / Credenciais

This app never stores credentials. The SICAR-PA Bearer token and `__cf_bm`
cookie are typed into the sidebar at runtime and live only in the Streamlit
session.

- Never commit a token, cookie or `.streamlit/secrets.toml` (it is in `.gitignore`).
- If you accidentally publish a token, log out of the SICAR-PA portal so the
  session is invalidated, then remove it from the repository history.

O app não guarda credenciais: o token e o cookie são informados na barra
lateral e ficam só na sessão do Streamlit. Nunca faça commit deles. Se um
token vazar, saia do portal SICAR-PA para invalidar a sessão e remova-o do
histórico do repositório.

## Personal data / Dados pessoais

CPF/CNPJ values are personal data under Brazil's LGPD. Do not include real
third-party values in issues, tests, fixtures or screenshots — use
fictitious ones.

CPF/CNPJ são dados pessoais pela LGPD. Use apenas valores fictícios em
issues, testes e capturas de tela.

## Reporting a vulnerability / Reportando uma vulnerabilidade

Please use GitHub's **private vulnerability reporting** (Security tab →
*Report a vulnerability*) instead of opening a public issue.

Use o **reporte privado de vulnerabilidades** do GitHub (aba Security →
*Report a vulnerability*) em vez de abrir uma issue pública.
