"""Os modelos de vetores que a carga sabe usar, com a forma de cada um.

A forma é a da medição (`avaliacao/funil.py`): o texto do trecho e o da pergunta levam o prefixo que o modelo pede, e
trocar o prefixo muda o vetor. `PADRAO` é o modelo da carga de hoje.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Modelo:
    """Um modelo de vetores: nome no Hugging Face, prefixos, dimensões do vetor, corte em tokens e meia precisão."""

    nome: str
    prefixo_trecho: str  # com {titulo} e {texto}
    prefixo_pergunta: str  # com {pergunta}
    dimensoes: int
    max_tokens: int
    meia_precisao: bool  # se aceita float16 na GPU

    def trecho(self, titulo: str, texto: str) -> str:
        """O texto que vai ao modelo para um trecho."""
        return self.prefixo_trecho.format(titulo=titulo, texto=texto)

    def no_manifesto(self) -> dict:
        """Os campos do manifesto que dizem o modelo, as dimensões e os prefixos."""
        return {"modelo": self.nome, "dimensoes": self.dimensoes,
                "prefixo_trecho": self.trecho("<título>", "").replace("\n", "\\n"),
                "prefixo_pergunta": self.prefixo_pergunta.format(pergunta="")}


PADRAO = Modelo("intfloat/multilingual-e5-large", "passage: {titulo}\n{texto}", "query: {pergunta}",
                dimensoes=1024, max_tokens=512, meia_precisao=True)
MODELOS = {modelo.nome: modelo for modelo in (
    PADRAO,
    # O cartão do modelo diz que as ativações dele não aceitam float16: fica em float32 também na GPU.
    Modelo("google/embeddinggemma-300m", "title: {titulo} | text: {texto}", "task: search result | query: {pergunta}",
           dimensoes=768, max_tokens=512, meia_precisao=False),
)}
