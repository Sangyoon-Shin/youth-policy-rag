"""LangGraph 구조 출력 — retrieve / generate 두 노드

    python -m scripts.print_graph
"""
from core import log
from rag.graph import build_graph


def main():
    log.utf8_stdout()
    g = build_graph().get_graph()
    print("노드:", [n for n in g.nodes])
    print("엣지:", [(e.source, e.target) for e in g.edges])
    print()
    try:
        print(g.draw_ascii())
    except Exception:
        pass
    print("\nMermaid:\n" + g.draw_mermaid())


if __name__ == "__main__":
    main()
