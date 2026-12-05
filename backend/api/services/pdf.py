"""PDF minimal (texte, une page A4, Helvetica, encodage WinAnsi) — sans dépendance externe."""


def _echapper(texte: str) -> bytes:
    brut = texte.encode('cp1252', errors='replace')
    return brut.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')


def document(lignes: list[tuple[str, int, bool]]) -> bytes:
    """`lignes` : (texte, taille en points, gras). Retourne les octets d'un PDF d'une page."""
    flux = [b'BT', b'50 800 Td']
    for texte, taille, gras in lignes:
        police = b'/F2' if gras else b'/F1'
        flux.append(police + b' %d Tf' % taille)
        flux.append(b'(' + _echapper(texte) + b') Tj')
        flux.append(b'0 -%d Td' % int(taille * 1.5))
    flux.append(b'ET')
    contenu = b'\n'.join(flux)
    objets = [
        b'<< /Type /Catalog /Pages 2 0 R >>',
        b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R '
        b'/Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>',
        b'<< /Length %d >>\nstream\n' % len(contenu) + contenu + b'\nendstream',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>',
    ]
    sortie = bytearray(b'%PDF-1.4\n')
    positions = []
    for i, obj in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += b'%d 0 obj\n' % i + obj + b'\nendobj\n'
    xref = len(sortie)
    sortie += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objets) + 1)
    for pos in positions:
        sortie += b'%010d 00000 n \n' % pos
    sortie += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objets) + 1, xref)
    return bytes(sortie)
