# Remporte CLI: ahorre tiempo en sus respuestas a licitaciones

*Traducción al español del [README](../../README.md). La versión francesa es la de
referencia. El método, las competencias y todos los documentos que produce la herramienta
están en francés.*

<p align="center">
  <a href="#cómo-funciona-en-la-práctica"><b>Cómo funciona</b></a> ·
  <a href="#el-recorrido"><b>El recorrido</b></a> ·
  <a href="#lo-que-recibe-al-final"><b>Lo que recibe</b></a> ·
  <a href="../integrations.md"><b>Instalación</b></a> ·
  <a href="#documentación-en-francés"><b>Documentación</b></a>
  <br>
  <a href="../../README.md">Versión francesa</a>
</p>

Repositorio de skills (plugin o CLI local) que permite a su IA acompañarle en sus respuestas
a licitaciones públicas francesas (*appels d'offres*).

Si utiliza una herramienta de IA generalista por sí sola para responder a sus licitaciones,
es probable que se encuentre con varios problemas ligados a las limitaciones del ejercicio:
el tamaño de los documentos, la exposición del contexto de su empresa, de sus herramientas,
métodos y referencias internas, por citar solo algunos. Este repositorio pretende dar
respuesta a estos problemas para las empresas que empiezan a responder a licitaciones y
servir de base para proyectos más ambiciosos.

Una herramienta de [Remporte](https://remporte.fr/outils/agent-ia/?utm_source=github&utm_medium=readme&utm_content=spanish),
el software de respuesta a licitaciones.

## ¿Cómo funciona en la práctica?

1. **Descarga este plugin y lo conecta a su agente de IA.** Pídale que lo haga: todo está
   documentado en este repositorio y pensado para instalarse con una sola petición.

   > « Installe Remporte CLI en suivant https://github.com/Remporte-dev/remporte-appels-offres/blob/main/docs/integrations.md » (instala Remporte CLI siguiendo esta guía)

2. **Pone en marcha la herramienta**, que crea su propia carpeta de trabajo en su ordenador:
   « Mets Remporte en route » (pon Remporte en marcha). Ya puede empezar a usar Remporte CLI.
3. **Para responder a una licitación, indíquele dónde está el pliego (*DCE*) en su
   ordenador**, y responde: « Aide-moi à répondre à cet appel d'offres :
   ~/Téléchargements/DCE-voirie.zip » (ayúdame a responder a esta licitación).

Instalación manual, agente por agente: [guía de instalación](../integrations.md) (en francés).

<details>
<summary><b>Qué ocurre durante la instalación</b></summary>

Su agente comprueba primero que puede ejecutar comandos y leer y escribir archivos. Después
instala dos cosas, cada una con su consentimiento:

- **la herramienta `remporte`**, un pequeño programa descargado de PyPI. Si falta `uv`, el
  componente que la instala, el agente le propone instalarlo también: se instala en su
  carpeta personal, sin derechos de administrador;
- **el plugin de Remporte** en su agente: las skills que le dan el método de respuesta a
  licitaciones y, en Claude Code, cuatro subagentes (lectura del *DCE*, redacción, revisión,
  control de coherencia).

Nada se ejecuta en segundo plano y no se crea ninguna cuenta: el plugin solo actúa cuando
usted le pide algo. Después vuelve a abrir su agente para que cargue el plugin.

</details>

<details>
<summary><b>Qué ocurre durante la puesta en marcha</b></summary>

« Mets Remporte en route »: el agente le acompaña paso a paso.

1. **El espacio de trabajo.** Le pregunta dónde crearlo: `~/Remporte` por defecto, o una
   carpeta compartida con su equipo (Drive, SharePoint). Crea en él dos carpetas:

   ```
   Remporte/
     ressources/                sus documentos y la ficha de la empresa
       prix/                    sus tarifas de proveedores y antiguos presupuestos rellenados
     DCEs/
       2026-05-mairie-voirie/   una carpeta por licitación
         dce/                   los documentos del pliego
         analyse/               un análisis por lote elegido
         chiffrage/             la valoración de cada lote elegido
         reponse/               los documentos que hay que entregar
   ```

2. **Sus documentos.** Le pide que deposite en `ressources/` lo que sirve para responder:
   referencias de contratos (cliente, importe, año, contacto), CV de las personas que
   presenta, certificaciones, cualificaciones y seguros, memorias anteriores (mejor las
   ganadoras), folleto, volumen de negocio y plantilla. Se leen Word, PDF, Excel y texto; un
   PDF escaneado lo transcribe su agente si sabe leer imágenes.
3. **El índice.** Indexa estos documentos para poder buscar en ellos y le dice cuántos
   pasajes ha encontrado.
4. **La ficha de la empresa.** La rellena a partir de sus documentos: razón social, número
   SIRET, volumen de negocio de los tres últimos ejercicios, plantilla, referencias, CV,
   certificaciones. Cada valor cita su documento de origen. Le muestra lo que ha encontrado y
   lo que falta; usted dicta el resto o añade el documento. No inventa nada: un valor que
   usted no da queda « à compléter » (por completar).

Todos los agentes leen esta ficha antes de trabajar: alimenta los formularios *DC1* y *DC2*,
el go/no-go y los medios humanos de la memoria. Así, cada nueva licitación encuentra sus
pruebas sin que tenga que volver a darlas.

</details>

> [!NOTE]
> **Aviso de confidencialidad.** Todo ocurre en su ordenador. No tenemos acceso a ninguno de
> sus datos: la herramienta no envía ninguna información a nuestros servidores. Solo su agente
> de IA transmite lo que lee a su proveedor de modelo, según las condiciones de su
> suscripción. La confianza no excluye el control: le invitamos a auditar este código antes de
> instalarlo. Detalles: [datos y confidencialidad](../../PRIVACY.md) (resumen en inglés al
> final).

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

Los precios pueden ir antes del go/no-go si quiere conocer el precio primero.

> [!IMPORTANT]
> Mientras una revisión señale un punto bloqueante, nada se envía al comprador.

## Lo que sigue siendo su decisión

Los lotes, el go/no-go, los precios, la decisión de redactar una memoria y su índice. El
agente recomienda, usted decide. Nunca fija un precio: introduce los suyos y comprueba los
totales.

La memoria no es obligatoria. Una vez fijado el precio, el agente le recuerda lo que dice el
reglamento de la consulta y le deja decidir.

## Lo que recibe al final

<table>
<tr>
<th align="left">Para el comprador · <code>reponse/</code></th>
<th align="left">Para usted · <code>export/</code></th>
</tr>
<tr>
<td valign="top">Todo lo que se envía al comprador. Memoria, cuadro de precios, acta de compromiso, archivos impuestos, <i>DC1</i>, <i>DC2</i>, <i>DC4</i>. Para un contrato dividido en lotes, una carpeta por lote elegido: <code>reponse/Lot &lt;id&gt; - &lt;título&gt;/</code>.</td>
<td valign="top">Sus documentos de trabajo. <code>analyse.html</code> (análisis y go/no-go, legibles por un directivo), <code>feuille-de-route.html</code> (avance, secciones, huecos por completar), <code>dossier.html</code> y <code>matrice-conformite.xlsx</code> (cada requisito y la sección que lo trata).</td>
</tr>
</table>

Su agente produce la memoria en Word con sus propias herramientas, en la plantilla de su
empresa si se la proporciona.

## Casos particulares

| Caso | Lo que hace el agente |
|---|---|
| **Marco de respuesta impuesto (*CRT*)** | La memoria reproduce su estructura tal cual. Cuando los requisitos están numerados, la herramienta enumera los que ninguna sección trata todavía. Una memoria que olvida un requisito pierde puntos sin que nadie lo note. |
| **Archivo Excel o Word impuesto** | El agente responde en el propio archivo del comprador, sin cambiar su estructura ni sus fórmulas. |
| **PDF escaneados** | La herramienta convierte cada página en imagen. Si su agente sabe leer imágenes, las transcribe, y el documento se lee y se busca después como los demás. Le indica qué documentos proceden de un escaneo, para que compruebe los importes en el original. |
| **Formatos antiguos `.doc` y `.xls`** | Se leen como los demás. Cuando hay que rellenarlos, la herramienta hace una copia editable en el formato actual en la carpeta de presentación. |
| **Límite de páginas** | Detectado en el *DCE* y recordado durante la redacción. |
| **Presentación oral** | Guion basado en los criterios, diapositivas en la plantilla de la empresa, preguntas probables del comprador. |
| **Elementos visuales** | Planificación, organigrama, esquema de método, para insertar en la memoria. |
| **Contratos privados** | El análisis, el índice, la redacción y la revisión funcionan. *DC1*, *DC2* y *DC4* solo se aplican a la contratación pública. |

## Límites

- La búsqueda de licitaciones queda fuera del alcance: la herramienta parte del *DCE* que
  usted ya tiene.
- Claude Code y Codex se comprueban en cada cambio en macOS, Linux y Windows. Los demás
  agentes reciben el mismo método, pero no todos se han probado en una sesión real.

## Documentación (en francés)

| Documento | Contenido |
|---|---|
| [TOOLS.md](../../TOOLS.md) | competencias, subagentes, comandos del CLI, guías de método |
| [README-TECH.md](../../README-TECH.md) | funcionamiento interno, archivos escritos, seguridad, dependencias incluidas, publicación |
| [docs/integrations.md](../integrations.md) | instalación y actualización, agente por agente |
| [CONTRIBUTING.md](../../CONTRIBUTING.md) | colaboradores y normas de contribución |
| [REMPORTE.md](../../REMPORTE.md) | lo que Remporte, el software en línea, añade al CLI, para los equipos que licitan a menudo |

## ¿Una pregunta, un bloqueo?

- **El tutorial del CLI**, paso a paso (en francés): [remporte.fr/outils/agent-ia/tutoriel](https://remporte.fr/outils/agent-ia/tutoriel/?utm_source=github&utm_medium=readme&utm_content=aide-es).
  Está en construcción: se están preparando tutoriales en vídeo.
- **Por correo**: contributeurs@open.remporte.fr. Indique su agente, su sistema (Windows, macOS o
  Linux) y el mensaje mostrado.
- **En GitHub**: abra una [issue](https://github.com/Remporte-dev/remporte-appels-offres/issues), sin *DCE* real ni documento de empresa.

## Licencia

[MIT](../../LICENSE). © Flowt (Remporte).
