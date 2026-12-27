# KQL ↔ SPL — tabla de equivalencias

Referencia de los operadores que este lab implementa (SPEC §9bis.2).
Mismo trabajo, dos lenguajes.

> **Por qué importa:** un analista que solo sabe un SIEM es un operador de una
> herramienta. Uno que traduce entre lenguajes entiende el *modelo*, y ese es
> el que pasa una entrevista donde usan el stack que no conoce.

---

## La diferencia estructural

Lo primero que confunde al cambiar de stack:

| | KQL | SPL |
|---|---|---|
| **Dónde arranca** | Nombre de tabla | `index=` + `sourcetype=` |
| **Primer filtro** | `\| where Campo == "x"` | `Campo="x"` *en la misma línea base* |
| **Subcadenas** | operadores con nombre (`contains`) | wildcards (`"*x*"`) |

```kusto
// KQL — el filtro es un operador más del pipeline
DeviceProcessEvents
| where DeviceName == "PC-VENTAS-01"
```

```spl
# SPL — el filtro va en la búsqueda base, sin operador
index=endpoint sourcetype="Sysmon:ProcessCreate" host="PC-VENTAS-01"
```

---

## Operadores

| Intención | KQL | SPL |
|---|---|---|
| Filtrar | `\| where X == "y"` | `X="y"` (base) |
| Negar | `\| where X != "y"` | `X!="y"` o `NOT X="y"` |
| Contiene | `\| where X contains "y"` | `X="*y*"` |
| Empieza con | `\| where X startswith "y"` | `X="y*"` |
| Termina en | `\| where X endswith "y"` | `X="*y"` |
| Lista de valores | `\| where X in ("a","b")` | `X IN ("a","b")` |
| Y / O | `and` / `or` | espacio / `OR` |
| Rango de tiempo | `\| where T between (datetime(..) .. datetime(..))` | `earliest=".." latest=".."` |
| Elegir columnas | `\| project a, b` | `\| table a, b` |
| Ordenar ↓ | `\| order by T desc` | `\| sort -_time` |
| Ordenar ↑ | `\| order by T asc` | `\| sort +_time` |
| Contar por grupo | `\| summarize count() by host` | `\| stats count by host` |
| Mínimo / máximo | `\| summarize min(T), max(T)` | `\| stats min(_time), max(_time)` |
| Contar distintos | `\| summarize dcount(X) by Y` | `\| stats dc(X) by Y` |
| Alias | `\| summarize Total = count()` | `\| stats count as Total` |
| **Agrupar por tiempo** | `\| summarize count() by bin(T, 1m)` | `\| timechart span=1m count` |
| Valores únicos | `\| distinct X` | `\| dedup X` |
| Primeras N filas | `\| top 10 by T` | `\| head 10` |
| Unir fuentes | `\| join kind=inner (Otra) on Clave` | `\| join max=0 Clave [search ...]` |

---

## Nombres de campo

El mismo dato se llama distinto en cada stack. Esto es lo que más cuesta al
cambiar, más que la sintaxis.

### Procesos

| Qué es | KQL (Defender XDR) | SPL (Sysmon) |
|---|---|---|
| Hora | `Timestamp` | `_time` |
| Host | `DeviceName` | `host` |
| Usuario | `AccountName` | `User` |
| Proceso padre (ruta) | `InitiatingProcessFolderPath` | `ParentImage` |
| Proceso padre (nombre) | `InitiatingProcessFileName` | *(no existe — usar `ParentImage="*nombre"`)* |
| Proceso (ruta) | `FolderPath` | `Image` |
| Proceso (nombre) | `FileName` | *(no existe — usar `Image="*nombre"`)* |
| Línea de comandos | `ProcessCommandLine` | `CommandLine` |

> **Diferencia práctica:** Defender te da el nombre del archivo ya separado de
> la ruta. En Splunk hay un solo campo y el nombre se saca con wildcard:
> `Image="*rundll32.exe"`. Por eso casi toda query SPL de endpoint lleva `*`.

### Red

| Qué es | KQL | SPL |
|---|---|---|
| Tabla / sourcetype | `DeviceNetworkEvents` | `Sysmon:NetworkConnect` |
| IP destino | `RemoteIP` | `DestinationIp` |
| Puerto destino | `RemotePort` | `DestinationPort` |
| Host/URL destino | `RemoteUrl` | `DestinationHostname` |

### DNS — **la diferencia más importante**

| | KQL | SPL |
|---|---|---|
| Dónde vive | `DeviceNetworkEvents` con `ActionType == "DnsQueryResponse"` | `Sysmon:DnsQuery` (sourcetype propio) |
| Dominio consultado | `RemoteUrl` | `QueryName` |
| Respuesta | `RemoteIP` | `QueryResults` |

**Defender no tiene tabla de DNS.** Las consultas DNS están mezcladas con las
conexiones de red. Si consultás `DeviceNetworkEvents` sin filtrar, te vienen
las dos cosas juntas — y es una fuente clásica de conteos equivocados.

### Registro

| Qué es | KQL | SPL |
|---|---|---|
| Tabla / sourcetype | `DeviceRegistryEvents` | `Sysmon:RegistryEvent` |
| Clave | `RegistryKey` | `TargetObject` |
| Nombre del valor | `RegistryValueName` | *(dentro de `TargetObject`)* |
| Dato | `RegistryValueData` | `Details` |

---

## La misma investigación, lado a lado

> El host y la IP de estos ejemplos son inventados (`203.0.113.0/24` es un
> rango que el estándar reserva para documentación): no corresponden a
> ningún caso del simulador.

**Pregunta:** ¿qué lanzó Word en PC-VENTAS-01?

```kusto
DeviceProcessEvents
| where DeviceName == "PC-VENTAS-01"
| where InitiatingProcessFileName == "WINWORD.EXE"
| project Timestamp, FileName, ProcessCommandLine
| order by Timestamp asc
```

```spl
index=endpoint sourcetype="Sysmon:ProcessCreate"
  host="PC-VENTAS-01" ParentImage="*WINWORD.EXE"
| table _time, Image, CommandLine
| sort +_time
```

**Pregunta:** ¿hay patrón de beaconing hacia esa IP?

```kusto
DeviceNetworkEvents
| where RemoteIP == "203.0.113.10"
| summarize count() by bin(Timestamp, 1m)
```

```spl
index=endpoint sourcetype="Sysmon:NetworkConnect"
  DestinationIp="203.0.113.10"
| timechart span=1m count
```

Si el resultado es *una conexión por minuto, durante minutos seguidos*, eso no
lo hace un humano. Es un implante llamando a casa.

---

## Operadores NO soportados en este lab

Si escribís uno de estos, el motor te lo dice y sugiere una alternativa:

`extract` · `parse` · `split` · `mv-expand` · `make-series` · `let` · `union` ·
`render` · `evaluate` · `rex` · `eval` · `lookup` · `transaction`

No es que no existan en el SIEM real — es que este lab implementa el
subconjunto que la investigación de incidentes necesita (SPEC §9bis.3). Cada
operador entra cuando un escenario concreto lo pide.
