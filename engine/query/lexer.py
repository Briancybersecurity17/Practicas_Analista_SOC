"""
Tokenizer compartido por los parsers de KQL y SPL.

Produce tokens con posición, para que los errores de sintaxis puedan señalar
exactamente dónde está el problema (SPEC §9bis.4: un operador soportado mal
escrito da un error seco y realista, como un SIEM de verdad).
"""

from dataclasses import dataclass

from errors import QuerySyntaxError, bil


@dataclass
class Token:
    kind: str      # IDENT NUMBER STRING OP PIPE LPAREN RPAREN LBRACKET RBRACKET COMMA DOTDOT EOF
    value: str
    pos: int

    def __repr__(self):
        return f"{self.kind}({self.value!r})"


# Operadores de más largo a más corto: <= debe ganarle a <
OPERATORS = ["==", "!=", "<=", ">=", "=~", "!~", "=", "<", ">", "-", "+"]

PUNCT = {
    "|": "PIPE",
    "(": "LPAREN",
    ")": "RPAREN",
    "[": "LBRACKET",
    "]": "RBRACKET",
    ",": "COMMA",
    "*": "STAR",
    # $left / $right de `join ... on $left.Campo == $right.Campo`
    # (SC-004, Task 3). Antes de esto, '$' no era un carácter válido en
    # ningún lado — agregarlo es puramente aditivo.
    "$": "DOLLAR",
}


def tokenize(text):
    tokens = []
    i = 0
    n = len(text)

    while i < n:
        ch = text[i]

        # Espacios y saltos de línea
        if ch.isspace():
            i += 1
            continue

        # Comentarios KQL: // hasta fin de línea
        if text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue

        # Strings: comillas simples o dobles
        if ch in ("'", '"'):
            quote = ch
            start = i
            i += 1
            buf = []
            while i < n and text[i] != quote:
                if text[i] == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    # Escapes reconocidos, como en KQL/SPL reales.
                    # \\ produce UNA barra: "CurrentVersion\\Run" coincide
                    # con el dato CurrentVersion\Run.
                    if nxt in ("\\", quote):
                        buf.append(nxt)
                        i += 2
                        continue
                    if nxt in ("n", "t", "r"):
                        buf.append({"n": "\n", "t": "\t", "r": "\r"}[nxt])
                        i += 2
                        continue
                    # Barra suelta antes de otra cosa: literal.
                    # Permite escribir rutas como "C:\Windows\System32".
                    buf.append("\\")
                    i += 1
                    continue
                buf.append(text[i])
                i += 1
            if i >= n:
                raise QuerySyntaxError(
                    bil(f"String sin cerrar: falta {quote}",
                        f"Unclosed string: missing {quote}"), position=start, query=text
                )
            i += 1
            tokens.append(Token("STRING", "".join(buf), start))
            continue

        # Rango de KQL: ..  (antes que los números, por el punto)
        if text.startswith("..", i):
            tokens.append(Token("DOTDOT", "..", i))
            i += 2
            continue

        # datetime(...) se trata como un literal entero: su contenido lleva
        # ':' y '-' que no son tokens del lenguaje.
        if text[i:i + 9].lower() == "datetime(":
            start = i
            j = i + 9
            depth = 1
            while j < n and depth > 0:
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            if depth != 0:
                raise QuerySyntaxError(
                    bil("datetime() sin cerrar", "Unclosed datetime()"), position=start, query=text
                )
            inner = text[i + 9:j].strip().strip("'\"")
            tokens.append(Token("DATETIME", inner, start))
            i = j + 1
            continue

        # Números (enteros y decimales)
        if ch.isdigit():
            start = i
            while i < n and (text[i].isdigit() or text[i] == "."):
                # No tragarse el .. de un rango
                if text[i] == "." and text.startswith("..", i):
                    break
                i += 1
            tokens.append(Token("NUMBER", text[start:i], start))
            continue

        # Identificadores: campos, operadores con nombre, tablas
        if ch.isalpha() or ch == "_":
            start = i
            while i < n and (text[i].isalnum() or text[i] in "_."):
                i += 1
            # Campo multivalor de Splunk (SC-004, Task 4): sufijo `{}`
            # literal antes de un '.' o al final del identificador, p. ej.
            # `Parameters{}.Value`. No es un uso genérico de llaves en
            # cualquier posición — solo este sufijo puntual, y solo
            # pegado al identificador que lo trae (nunca aislado: `{`/`}`
            # sueltos siguen sin ser válidos en ningún otro lado, como
            # antes de este cambio). Se repite el chequeo por si el
            # identificador sigue con más segmentos después (`.Name`).
            while text.startswith("{}", i):
                i += 2
                while i < n and (text[i].isalnum() or text[i] in "_."):
                    i += 1
            # Operadores con guion (mv-expand, make-series). Solo se absorbe el
            # guion si va seguido de letra y venimos de un pipe: así el nombre
            # llega entero al error didáctico en vez de truncarse en 'mv'.
            while (
                i + 1 < n
                and text[i] == "-"
                and text[i + 1].isalpha()
                and tokens
                and tokens[-1].kind == "PIPE"
            ):
                i += 1
                while i < n and (text[i].isalnum() or text[i] == "_"):
                    i += 1
            tokens.append(Token("IDENT", text[start:i], start))
            continue

        # Operadores KQL negados con nombre: !contains, !startswith,
        # !endswith (sintaxis real de Kusto). != y !~ ya se resuelven en
        # el loop de operadores simbólicos (el siguiente carácter ahí es
        # '=' o '~', nunca una letra, así que no compiten con esta rama).
        if ch == "!" and i + 1 < n and text[i + 1].isalpha():
            start = i
            i += 1
            while i < n and (text[i].isalnum() or text[i] == "_"):
                i += 1
            tokens.append(Token("IDENT", text[start:i], start))
            continue

        # Operadores simbólicos
        matched = False
        for op in OPERATORS:
            if text.startswith(op, i):
                tokens.append(Token("OP", op, i))
                i += len(op)
                matched = True
                break
        if matched:
            continue

        # Puntuación
        if ch in PUNCT:
            tokens.append(Token(PUNCT[ch], ch, i))
            i += 1
            continue

        raise QuerySyntaxError(
            bil(f"Carácter inesperado: {ch!r}", f"Unexpected character: {ch!r}"), position=i, query=text
        )

    tokens.append(Token("EOF", "", n))
    return tokens


class TokenStream:
    """Cursor sobre los tokens, con los helpers que usan ambos parsers."""

    def __init__(self, tokens, source_text=""):
        self.tokens = tokens
        self.pos = 0
        self.source = source_text

    def peek(self, offset=0):
        idx = min(self.pos + offset, len(self.tokens) - 1)
        return self.tokens[idx]

    def next(self):
        tok = self.peek()
        if tok.kind != "EOF":
            self.pos += 1
        return tok

    def at(self, kind, value=None):
        tok = self.peek()
        if tok.kind != kind:
            return False
        if value is None:
            return True
        return tok.value.lower() == value.lower()

    def at_keyword(self, *words):
        tok = self.peek()
        return tok.kind == "IDENT" and tok.value.lower() in [w.lower() for w in words]

    def accept(self, kind, value=None):
        if self.at(kind, value):
            return self.next()
        return None

    def expect(self, kind, value=None, what=None):
        tok = self.peek()
        if self.at(kind, value):
            return self.next()
        expected = what or (f"'{value}'" if value else kind)
        got = bil("fin de la query", "end of query") if tok.kind == "EOF" else f"'{tok.value}'"
        raise QuerySyntaxError(
            bil(f"Se esperaba {expected}, se encontró {got}",
                f"Expected {expected}, found {got}"),
            position=tok.pos,
            query=self.source,
        )

    def at_end(self):
        return self.peek().kind == "EOF"
