# Informe de incidente — SOC

> Plantilla profesional (SPEC §12.2). Se califica por **accionable**, no por
> completo. El resumen ejecutivo tiene que bastar para decidir: si hay que
> leer el cuerpo para saber qué hacer, el informe falla.
>
> Borrá estas notas al completar.

---

## Resumen ejecutivo

```
SEVERIDAD:   [Crítica | Alta | Media | Baja]
CONFIDENCE:  [Alta | Media-Alta | Media | Baja]
ESTADO:      [Malicioso confirmado | Sospechoso | Falso positivo | En investigación]
ACTIVO:      [host(s) principal(es)]
ACCIÓN:      [Contain / Block / Detect / Hunt / Monitor / Escalate]
```

**Assessment (3-5 líneas):**

<!-- Qué pasó, en lenguaje que un manager entienda. Sin jerga innecesaria.
     CONFIDENCE y ACCIÓN salen de la matriz de acción (§11): el informe
     comunica la decisión, no la reabre. -->


---

## Assessment técnico

<!-- Qué pasó, con detalle. Citá eventos: "(evt-0041)".
     REGLA: toda afirmación factual lleva su evento. Sin cita, es inferencia
     y hay que marcarla como tal (§13.2, rúbrica dim. 7). -->


**Nivel de confianza y por qué:**

<!-- No alcanza con decir "alta". ¿Qué evidencia la sostiene? -->


---

## Alcance / impacto conocido

<!-- CUIDADO: "lo que investigué" ≠ "lo que está comprometido".
     Un alcance incompleto hace que IR arranque con el mapa equivocado.
     Es la dimensión 2 de la rúbrica y la causa #1 de re-compromiso. -->

**Hosts afectados:**

**Cuentas afectadas:**

**Persistencia encontrada:**


---

## Timeline

<!-- La CADENA DE ATAQUE, no un volcado de eventos crudos.
     Cada línea: hora · qué pasó · evento que lo sostiene. -->

| Hora | Qué pasó | Evidencia |
|------|----------|-----------|
|      |          |           |


---

## IOCs, IOAs y TTPs

**IOCs** *(artefactos — caducan)*

<!-- Hashes, IPs, dominios, rutas. Solo los accionables. -->


**IOAs** *(comportamientos — sobreviven al rebuild del atacante)*

<!-- Ej: "WINWORD.EXE lanzando rundll32 con ,DllRegisterServer" -->


**TTPs (MITRE ATT&CK)**

<!-- SOLO donde hay un evento que lo sostenga (checklist ítem 3).
     Etiquetar porque "la historia encaja" es inferencia disfrazada de dato
     y RESTA en la dimensión 7. Formato: T1218.011 — Rundll32 (evt-0041) -->


---

## Acciones ejecutadas vs. recomendadas

<!-- Separadas. IR necesita saber qué está hecho y qué no. -->

**Ya ejecutado:**

- [ ]

**Recomendado (pendiente de aprobación):**

- [ ]


---

## Gaps y siguientes pasos

<!-- LA SECCIÓN MÁS VALIOSA (15% de la nota).
     Qué NO pudiste determinar. Omitir gaps para parecer competente es el
     fallo más caro: IR asume cobertura que no existe.

     "No pude determinar si la cuenta de servicio fue usada en otros hosts"
     es más útil que el silencio. -->


---

## Escalado

**¿Escala a IR?** [Sí / No]

**Justificación contra criterios** *(ver rubrics/escalation.yaml)*:


<!-- Si escalás, completá también templates/ir-handoff.md -->
