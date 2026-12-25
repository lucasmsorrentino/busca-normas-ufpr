"""Os comandos do estudo: `python -m estudo <comando>`.

A tabela é fixa. Cada comando aponta para um módulo e uma função, carregados só na hora de rodar: quem só analisa não
precisa ter instalado o que as rodadas de vetores e de LLM usam. A função recebe a lista de argumentos que vem depois do
nome do comando e devolve o código de saída (0, ou nada, quando terminou bem).

Comando desconhecido, ou cujo módulo ainda não existe, sai com o código 2.
"""

import importlib
import sys

COMANDOS = {
    "coletar": "estudo.coleta:main",
    "montar": "estudo.montar:main",
    "validar-dados": "estudo.dados:main",
    "vetores": "estudo.denso:main",
    "reordenar": "estudo.llm:main",
    "analisar": "estudo.analise:main",
    "figuras": "estudo.figuras:main",
    "site": "estudo.site:main",
    "tudo": "estudo.__main__:tudo",
}
PASSOS_DO_TUDO = ("validar-dados", "analisar", "figuras")


def rodar(comando: str, argumentos: list[str]) -> int:
    """Carrega o módulo do comando, só agora, e roda a função dele."""
    nome, funcao = COMANDOS[comando].split(":")
    try:
        modulo = importlib.import_module(nome)
    except ModuleNotFoundError as erro:
        if erro.name != nome:  # o módulo existe, e o que falta é uma dependência dele
            raise
        print(f"{comando}: comando ainda não implementado", file=sys.stderr)
        return 2
    return getattr(modulo, funcao)(argumentos) or 0


def tudo(argumentos: list[str]) -> int:
    """Confere os dados, analisa e desenha as figuras. Para no primeiro passo que falhar, com o código dele."""
    if argumentos:
        print("tudo: não aceita argumentos", file=sys.stderr)
        return 2
    for comando in PASSOS_DO_TUDO:
        if codigo := rodar(comando, []):
            return codigo
    return 0


def main(argumentos: list[str]) -> int:
    """Roda um comando e devolve o código de saída."""
    if not argumentos or argumentos[0] not in COMANDOS:
        print(f"uso: python -m estudo <comando> [opções]\ncomandos: {', '.join(COMANDOS)}", file=sys.stderr)
        return 2
    return rodar(argumentos[0], argumentos[1:])


if __name__ == "__main__":
    # Os títulos e as ementas podem ter letra que o terminal não tem: ela sai escapada, em vez de derrubar o comando.
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
