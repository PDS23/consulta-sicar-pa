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

The optional WMS complement can return holder names and CPF/CNPJ from SEMAS-PA's
public service. This project only facilitates that access and is not
responsible for how it is used; query one property at a time, for a legitimate
purpose, and never commit or publish what it returns. Exported GeoJSON omits
personal data.

CPF/CNPJ são dados pessoais pela LGPD. Use apenas valores fictícios em
issues, testes e capturas de tela.

O complemento WMS opcional pode retornar nome e CPF/CNPJ de titulares do serviço
público da SEMAS-PA. O projeto apenas facilita esse acesso e não se
responsabiliza pelo uso; consulte um imóvel por vez, com finalidade legítima, e
nunca versione ou publique o que ele retornar. O GeoJSON exportado não contém
dados pessoais.

## Reporting a vulnerability / Reportando uma vulnerabilidade

Please use GitHub's **private vulnerability reporting** (Security tab →
*Report a vulnerability*) instead of opening a public issue.

Use o **reporte privado de vulnerabilidades** do GitHub (aba Security →
*Report a vulnerability*) em vez de abrir uma issue pública.
