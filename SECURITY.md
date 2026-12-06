# Política de segurança

## Âmbito

Este repositório é um **protótipo académico** (Segurança de Redes e Sistemas de Informação, ISCTE). Usa apenas **dados sintéticos** e não se destina a produção. Não há versões publicadas nem suporte com correções de segurança: só a versão atual do ramo `main` é mantida, até ao fim do projeto.

| Versão | Suportada |
|---|---|
| `main` (atual) | ✅ |
| Commits anteriores | ❌ |

## Reportar uma vulnerabilidade

Não abram uma *issue* pública para problemas de segurança. Usem o aviso privado do GitHub: separador **Security** → **Report a vulnerability**. Se essa opção não estiver ativa, contactem os autores do repositório diretamente.

Indiquem, se possível:

- o componente afetado (`middleware/`, `backend/`, `policies/`, `scripts/`);
- os passos para reproduzir o problema e o pedido HTTP usado;
- o impacto: que dados ou que perfil ficam expostos.

Respondemos assim que possível durante o semestre. Cada problema confirmado é corrigido com um teste automático que o reproduz, como os de [`tests/test_seguranca.py`](tests/test_seguranca.py).

## Limitações conhecidas

Estas limitações são conhecidas e estão documentadas em [`docs/fase7-validacao.md`](docs/fase7-validacao.md); não é preciso reportá-las:

- não há TLS entre cliente e middleware nem entre middleware e backend;
- os segredos ficam num ficheiro `.env`, sem cofre de segredos nem rotação de chaves;
- os tokens usam HS256 (chave simétrica): quem tiver o `JWT_SECRET` pode emitir tokens de qualquer perfil;
- o middleware corre num único processo, sem réplicas: é um ponto único de falha para a disponibilidade;
- mascaragem e pseudonimização reduzem a exposição, mas não equivalem a anonimização.

## Segredos

O `.env` nunca vai para o Git. O [`.env.example`](.env.example) tem só marcadores (`<gerar>`), e o middleware recusa arrancar com segredos com menos de 32 caracteres. Para gerar um segredo:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```
