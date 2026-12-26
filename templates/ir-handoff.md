# Handoff a IR — INC-<AAAA-MMDD-NNN>

> **El único criterio que importa:** IR tiene que poder arrancar sin
> re-investigar lo que ya hiciste y sin preguntarte nada.
>
> Cada pregunta que tendrían que hacerte es un punto menos. Borrá estas
> notas al completar.

---

## POR QUÉ ESCALA

<!-- El trigger concreto de rubrics/escalation.yaml, no "es grave".
     Ej: "credenciales de svc_reportes comprometidas (privileged_credentials)
     + persistencia en FIN-SRV-02, activo crítico" -->


---

## ESTADO AHORA

<!-- ¿El adversario sigue activo? Hora del último evento observado.
     IR necesita saber si tiene que correr o si tiene tiempo.
     Ej: "adversario activo · último evento 09:47 (hace 12 min)" -->


---

## YA EJECUTADO

<!-- Con hora. Qué está contenido y desde cuándo. -->

- [ ] ✅
- [ ] ✅

---

## NO HECHO / GAPS

<!-- LA SECCIÓN QUE MÁS DISTINGUE UN BUEN HANDOFF (20% de la nota).

     Lo que NO hiciste, CON EL PORQUÉ. Un "no hice X porque Y" le ahorra a
     IR quince minutos y una decisión a ciegas:

       ❌ svc_reportes NO deshabilitada — rompería los backups de reportes,
          requiere decisión de IR
       · alcance de svc_reportes sin determinar
       · FIN-SRV-02 no contenido (producción, fuera de mi autoridad)
       · sin análisis del DLL — no hay sandbox disponible en el turno

     Omitir esto hace que IR asuma cobertura que no existe. -->


---

## ACCESO

<!-- Dónde está tu trabajo: queries guardadas, timeline, evidencia.
     Ej: "queries en progress/brian/session-SC-001.json
          timeline reconstruido en el informe adjunto" -->


---

## CONTACTO

<!-- Quién sos y hasta cuándo estás. IR necesita saber a quién llamar
     y si vas a estar cuando llamen. -->

**Analista:**
**Turno hasta:**
