"""Un montant en euros écrit en toutes lettres, en français.

Orthographe traditionnelle : `vingt et un`, `soixante et onze`, `quatre-vingts` et
`deux cents` prennent leur `s` quand rien ne les suit (et devant `million` ou
`milliard`, noms), jamais devant `mille`. Les millions et milliards exacts se terminent
par `d'euros`. Les centimes nuls ne s'écrivent pas.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

_PETITS = ("zéro", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf",
           "dix", "onze", "douze", "treize", "quatorze", "quinze", "seize")
_DIZAINES = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}
_PLAFOND = 10 ** 12          # douze chiffres : au-delà, le montant n'est pas écrit


def _moins_de_cent(n: int, final: bool = False) -> str:
    """0 à 99 ; `final` : `quatre-vingts` prend son `s` (rien ne le suit dans le groupe)."""
    if n < 17:
        return _PETITS[n]
    if n < 20:
        return "dix-" + _PETITS[n - 10]
    dizaine, unite = divmod(n, 10)
    if dizaine in _DIZAINES:
        nom = _DIZAINES[dizaine]
        if unite == 0:
            return nom
        return f"{nom} et un" if unite == 1 else f"{nom}-{_PETITS[unite]}"
    if dizaine == 7:                                   # soixante-dix à soixante-dix-neuf
        reste = 10 + unite
        return "soixante et onze" if reste == 11 else f"soixante-{_moins_de_cent(reste)}"
    # 80 à 99 : quatre-vingt(s), quatre-vingt-un, quatre-vingt-onze…
    if n == 80:
        return "quatre-vingts" if final else "quatre-vingt"
    return f"quatre-vingt-{_moins_de_cent(n - 80)}"


def _moins_de_mille(n: int, final: bool = False) -> str:
    """1 à 999 ; `final` : `cents` et `quatre-vingts` prennent leur `s`."""
    centaines, reste = divmod(n, 100)
    if centaines == 0:
        return _moins_de_cent(reste, final)
    tete = "cent" if centaines == 1 else f"{_PETITS[centaines]} cent"
    if reste == 0:
        return tete + ("s" if centaines > 1 and final else "")
    return f"{tete} {_moins_de_cent(reste, final)}"


def _entier(n: int) -> str:
    """Un entier de 0 à 999 999 999 999, sans le nom de la monnaie."""
    if n == 0:
        return "zéro"
    milliards, reste = divmod(n, 10 ** 9)
    millions, reste = divmod(reste, 10 ** 6)
    milliers, unites = divmod(reste, 1000)
    morceaux = []
    if milliards:
        morceaux.append(f"{_moins_de_mille(milliards, True)} milliard"
                        + ("s" if milliards > 1 else ""))
    if millions:
        morceaux.append(f"{_moins_de_mille(millions, True)} million"
                        + ("s" if millions > 1 else ""))
    if milliers:                                       # « mille » est invariable
        morceaux.append("mille" if milliers == 1 else f"{_moins_de_mille(milliers)} mille")
    if unites:
        morceaux.append(_moins_de_mille(unites, True))
    return " ".join(morceaux)


def montant_en_lettres(montant) -> str | None:
    """`1 234,56` donne « mille deux cent trente-quatre euros et cinquante-six
    centimes ». Le montant est arrondi au centime (demi vers le haut). `None` pour un
    montant négatif, absent ou de plus de douze chiffres."""
    if montant is None:
        return None
    valeur = Decimal(str(montant)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if valeur < 0 or valeur >= _PLAFOND:
        return None
    euros, centimes = divmod(int(valeur * 100), 100)
    exact = euros >= 10 ** 6 and euros % 10 ** 6 == 0
    unite = "d'euros" if exact else "euro" if euros < 2 else "euros"
    texte = f"{_entier(euros)} {unite}"
    if centimes:
        texte += f" et {_moins_de_cent(centimes, True)} centime" + ("s" if centimes > 1 else "")
    return texte
