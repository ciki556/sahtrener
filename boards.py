"""Render a board SVG for a mistake: red arrow = move played, green arrow = best move."""
import chess
import chess.svg

COLORS = {
    "square light": "#e9e4d4",
    "square dark": "#8aa07a",
    "margin": "transparent",
    "coord": "#6b7566",
}


def board_svg(fen, played_san, best_san, flip):
    b = chess.Board(fen)
    arrows = []
    if best_san:
        mv = b.parse_san(best_san)
        arrows.append(chess.svg.Arrow(mv.from_square, mv.to_square, color="#2f8f4ecc"))
    if played_san and played_san != best_san:
        mv = b.parse_san(played_san)
        arrows.append(chess.svg.Arrow(mv.from_square, mv.to_square, color="#c2412dcc"))
    svg = chess.svg.board(b, arrows=arrows, flipped=flip, size=320, coordinates=True, colors=COLORS)
    return svg.replace("<svg ", '<svg role="img" aria-label="pozicija" ', 1)


def puzzle_svg(fen, flip):
    b = chess.Board(fen)
    return chess.svg.board(b, flipped=flip, size=320, coordinates=True, colors=COLORS)
