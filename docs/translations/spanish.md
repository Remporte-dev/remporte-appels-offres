# Remporte CLI: responder a licitaciones públicas francesas con su agente de IA

*Traducción al español del [README](../../README.md). La versión francesa es la de
referencia. El método, las competencias y todos los documentos que produce la herramienta
están en francés.*

Remporte CLI ayuda a su agente de IA (Claude Code, Codex, Gemini CLI, Pi…) a preparar la
oferta para un contrato público francés (*marché public*): lectura del pliego (*DCE*),
elección de los lotes, análisis, decisión de licitar (go/no-go), precios, memoria técnica
(*mémoire technique*), revisiones, control de coherencia y formularios oficiales de
candidatura *DC1*, *DC2* y *DC4*. Gratuito, de código abierto, sin cuenta.

Usted entrega el *DCE* a su agente y le pide, en francés: « Aide-moi à répondre à cet appel
d'offres » (ayúdame a responder a esta licitación). No hay ningún comando que escribir. El
agente lee todos los documentos, sigue un método escrito por personas que responden a
licitaciones, le pide que decida en los momentos importantes y produce una oferta que usted
revisa antes de presentarla.

Una herramienta de [Remporte](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=readme&utm_content=spanish),
el software de respuesta a licitaciones.

---

## El recorrido

```mermaid
flowchart LR
    DCE[DCE.zip] --> P[documentos e índice] --> T[reparto por lotes]
    T --> C{usted elige<br/>los lotes}
    C --> A[análisis de cada lote<br/>y preguntas al comprador]
    A --> G{go / no-go}
    G -->|go| CH[precios<br/>con sus tarifas]
    CH --> M{¿memoria?}
    M -->|sí| PL[índice] --> R[redacción] --> RL[revisión]
    M -->|no| AP[otros documentos]
    RL --> AP
    AP --> CO[control de coherencia] --> E[presentación]
    B[(sus documentos<br/>ressources/)] -.-> R
```

El agente lee todo el *DCE* antes de hacerle la menor pregunta. Después le presenta al
comprador, el objeto del contrato, los lotes con su opinión sobre cada uno y la fecha límite
de presentación, y le propone una fecha interna tres días hábiles antes.

| Etapa | Qué hace el agente | Qué obtiene usted |
|---|---|---|
| Documentos | Inventaría los documentos (*RC* reglamento de la consulta, *CCAP* y *CCTP* pliegos de cláusulas administrativas y técnicas, *CRT* marco de respuesta, *AE* acta de compromiso, *BPU* y *DPGF* cuadros de precios…), señala los que no puede leer y los formatos impuestos por el comprador | `01-pieces.md` |
| Índice y reparto por lotes | Resume cada documento, lo asigna a su lote o a los documentos comunes, da una opinión sobre cada lote según su actividad | `00-index.md`, `memoire/lots.json` |
| Elección de los lotes | Le presenta el contrato y registra los lotes que usted elige, aunque solo haya uno | `memoire/rapport-lots.html` |
| Análisis por lote | Recoge los criterios de adjudicación ponderados, los documentos que hay que entregar, las incoherencias entre documentos y las preguntas para el comprador, cada punto con su fuente en el *DCE* | `analyse/lot-<id>.md` y `.json` |
| Go/no-go | Prepara la decisión de licitar y la lista de lo que hay que reunir | `03-go-no-go.md` |
| Precios | Rellena el cuadro de precios del comprador (*BPU*, *DPGF*, *DQE*) con sus precios, sin tocar su estructura ni sus fórmulas, y comprueba los totales | `reponse/` |
| Índice de la memoria | Ajusta la estructura de la memoria al marco de respuesta impuesto o, en su defecto, a los criterios del *RC* | `04-plan.md` |
| Redacción | Escribe la memoria sección por sección, con pruebas tomadas de sus documentos | `sections/` |
| Revisiones | Hace revisar cada etapa por un agente que no la ha producido y luego puntúa la memoria con la tabla de evaluación del comprador | `relectures/`, `05-relecture.md` |
| Coherencia | Contrasta importes, plazos, personal, subcontratistas y compromisos de un documento a otro | `06-coherence.md` |
| Candidatura y presentación | Rellena *DC1*, *DC2* y *DC4* en los formularios oficiales, prepara los archivos impuestos y enumera lo que usted aún debe aportar o firmar | `candidature/valeurs.json`, `reponse/`, `export/` |

Los precios pueden ir antes del go/no-go si quiere conocer el precio primero. Mientras una
revisión señale un punto bloqueante, nada se envía al comprador.

## Lo que sigue siendo su decisión

Los lotes, el go/no-go, los precios, la decisión de redactar una memoria y su índice. El
agente recomienda, usted decide. Nunca fija un precio: introduce los suyos y comprueba los
totales.

La memoria no es obligatoria. Una vez fijado el precio, el agente le recuerda lo que dice el
reglamento de la consulta y le deja decidir.

## Lo que recibe al final

- **`reponse/`**: todo lo que se envía al comprador. Memoria, cuadro de precios, acta de
  compromiso, archivos impuestos, *DC1*, *DC2*, *DC4*. Para un contrato dividido en lotes,
  una carpeta por lote elegido: `reponse/Lot <id> - <título>/`.
- **`export/`**: sus documentos de trabajo. `analyse.html` (análisis y go/no-go, legibles
  por un directivo), `feuille-de-route.html` (avance, secciones, huecos por completar),
  `dossier.html` y `matrice-conformite.xlsx` (cada requisito y la sección que lo trata).

Su agente produce la memoria en Word con sus propias herramientas, en la plantilla de su
empresa si se la proporciona.

## Casos particulares

- **Marco de respuesta impuesto (*CRT*)**: la memoria reproduce su estructura tal cual.
  Cuando los requisitos están numerados, la herramienta enumera los que ninguna sección trata
  todavía. Una memoria que olvida un requisito pierde puntos sin que nadie lo note.
- **Archivo Excel o Word impuesto**: el agente responde en el propio archivo del comprador,
  sin cambiar su estructura ni sus fórmulas.
- **Formatos antiguos `.doc` y `.xls`**: se leen como los demás. Cuando hay que rellenarlos,
  la herramienta hace una copia editable en el formato actual en la carpeta de presentación.
- **Límite de páginas**: detectado en el *DCE* y recordado durante la redacción.
- **Presentación oral**: guion basado en los criterios, diapositivas en la plantilla de la
  empresa, preguntas probables del comprador.
- **Elementos visuales**: planificación, organigrama, esquema de método, para insertar en la
  memoria.
- **Contratos privados**: el análisis, el índice, la redacción y la revisión funcionan.
  *DC1*, *DC2* y *DC4* solo se aplican a la contratación pública.

## Los documentos de su empresa

```
Remporte/
  ressources/                sus referencias, CV, certificaciones, memorias anteriores
                             y fiche-entreprise.md (ficha de la empresa)
  DCEs/
    2026-05-mairie-voirie/   una carpeta por licitación
      dce/                   los documentos del pliego
      analyse/               un análisis por lote elegido
      reponse/               los documentos que hay que entregar
```

En el primer uso, el agente prepara este espacio, indexa sus documentos y construye la ficha
de la empresa que leerán todos los agentes. Así, cada nueva licitación encuentra sus pruebas
sin que tenga que volver a darlas.

## Primeros pasos

```bash
uv tool install --upgrade remporte     # o: pipx install remporte
```

**Claude Code**, en una conversación:

```
/plugin marketplace add Remporte-dev/remporte-appels-offres
/plugin install remporte@remporte
```

**Codex**, en el terminal:

```bash
codex plugin marketplace add Remporte-dev/remporte-appels-offres
codex plugin add remporte@remporte
```

Después pida a su agente, en francés:

- « Aide-moi à répondre à cet appel d'offres : ~/Téléchargements/DCE-voirie.zip » (ayúdame a
  responder a esta licitación)
- « Je prends le lot 3 » (me quedo con el lote 3) o « Reprends le dossier voirie » (retoma la
  oferta de obras viales)
- « Vérifie que chaque exigence du cadre de réponse est traitée dans le mémoire » (comprueba
  que cada requisito del marco de respuesta está tratado en la memoria)
- « Remplis le DC1 et le DC2 pour ce marché » (rellena el DC1 y el DC2 de este contrato)

Gemini CLI, Hermes, OpenClaw, Pi, Muse, ChatGPT Work y cualquier agente capaz de ejecutar un
comando: [guía de instalación por agente](../integrations.md) (en francés).

Python 3.10 o posterior; `uv` lo instala si falta. Su agente necesita su propia suscripción
o clave: Remporte CLI no la proporciona.

## Límites

- Los PDF escaneados, sin texto, no se leen: el inventario los señala.
- La búsqueda de licitaciones queda fuera del alcance: la herramienta parte del *DCE* que
  usted ya tiene.
- Claude Code y Codex se comprueban en cada cambio en macOS, Linux y Windows. Los demás
  agentes reciben el mismo método, pero no todos se han probado en una sesión real.

## Confidencialidad

La herramienta trabaja con los archivos del entorno donde usted la ejecuta, en su ordenador o
en la nube. No hace ninguna llamada de red y no envía nada a Remporte. Los documentos que lee
su agente los procesa su proveedor de modelo, según sus condiciones.
Detalles: [datos y confidencialidad](../../PRIVACY.md) (resumen en inglés al final).

## Remporte, el software

Remporte CLI es gratuito y lo seguirá siendo. Para los equipos que licitan a menudo,
Remporte, el software en línea, añade lo que este repositorio no contiene: control de
conformidad de los precios, base de precios con fuentes, documentos con el formato de su
empresa y base de conocimiento compartida por el equipo. Presentación (en francés):
[remporte.fr/outils/agent-ia](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=readme&utm_content=spanish-logiciel#aller-plus-loin).

## Documentación (en francés)

| Documento | Contenido |
|---|---|
| [TOOLS.md](../../TOOLS.md) | competencias, subagentes, comandos del CLI, guías de método |
| [README-TECH.md](../../README-TECH.md) | funcionamiento interno, archivos escritos, seguridad, dependencias incluidas, publicación |
| [docs/integrations.md](../integrations.md) | instalación y actualización, agente por agente |
| [CONTRIBUTING.md](../../CONTRIBUTING.md) | colaboradores y normas de contribución |

## Licencia

[MIT](../../LICENSE). © Flowt (Remporte).
