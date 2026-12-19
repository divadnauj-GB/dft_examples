Technology {
    name = "ihp_sg13g2"
    dielectric = 4.1
    unitTimeName = "ns"
    timePrecision = 1000
    unitLengthName = "micron"
    lengthPrecision = 1000
    gridResolution = 5
    unitVoltageName = "V"
    voltagePrecision = 1000000
    unitCurrentName = "mA"
    currentPrecision = 1000000
    unitPowerName = "mW"
    powerPrecision = 1000000
    unitResistanceName = "kOhm"
    resistancePrecision = 10000000
    unitCapacitanceName = "pf"
    capacitancePrecision = 10000000
    unitInductanceName = "nh"
    inductancePrecision = 100
}

Tile "CoreSite" {
    width = 0.48
    height = 3.78
}


Layer "Cont" {
    layerNumber = 1
    maskName = "polyCont"
    minWidth = 0.1600
    minSpacing = 0.1800
    unitMinResistance = 0.022000
    unitNomResistance = 0.022000
    unitMaxResistance = 0.022000
}

Layer "Metal1" {
    layerNumber = 2
    maskName = "metal1"
    pitch = 0.4200
    defaultWidth = 0.1600
    minWidth = 0.1600
    minSpacing = 0.1800
    unitTileName = "CoreSite"
    routingDirection = horizontal
    unitMinResistance = 0.000135
    unitNomResistance = 0.000135
    unitMaxResistance = 0.000135
    unitMinCapacitance = 0.00015
    unitNomCapacitance = 0.00015
    unitMaxCapacitance = 0.00015
}

Layer "Via1" {
    layerNumber = 3
    maskName = "via1"
    minWidth = 0.1900
    minSpacing = 0.2200
    unitMinResistance = 0.020000
    unitNomResistance = 0.020000
    unitMaxResistance = 0.020000
}

Layer "Metal2" {
    layerNumber = 4
    maskName = "metal2"
    pitch = 0.4800
    defaultWidth = 0.2000
    minWidth = 0.2000
    minSpacing = 0.2100
    unitTileName = "CoreSite"
    routingDirection = vertical
    unitMinResistance = 0.000103
    unitNomResistance = 0.000103
    unitMaxResistance = 0.000103
    unitMinCapacitance = 0.00015
    unitNomCapacitance = 0.00015
    unitMaxCapacitance = 0.00015
}

Layer "Via2" {
    layerNumber = 5
    maskName = "via2"
    minWidth = 0.1900
    minSpacing = 0.2200
    unitMinResistance = 0.020000
    unitNomResistance = 0.020000
    unitMaxResistance = 0.020000
}

Layer "Metal3" {
    layerNumber = 6
    maskName = "metal3"
    pitch = 0.4200
    defaultWidth = 0.2000
    minWidth = 0.2000
    minSpacing = 0.2100
    unitTileName = "CoreSite"
    routingDirection = horizontal
    unitMinResistance = 0.000103
    unitNomResistance = 0.000103
    unitMaxResistance = 0.000103
    unitMinCapacitance = 0.00015
    unitNomCapacitance = 0.00015
    unitMaxCapacitance = 0.00015
}

Layer "Via3" {
    layerNumber = 7
    maskName = "via3"
    minWidth = 0.1900
    minSpacing = 0.2200
    unitMinResistance = 0.000680
    unitNomResistance = 0.000680
    unitMaxResistance = 0.000680
}

Layer "Metal4" {
    layerNumber = 8
    maskName = "metal4"
    pitch = 0.4800
    defaultWidth = 0.2000
    minWidth = 0.2000
    minSpacing = 0.2100
    unitTileName = "CoreSite"
    routingDirection = vertical
    unitMinResistance = 0.000103
    unitNomResistance = 0.000103
    unitMaxResistance = 0.000103
    unitMinCapacitance = 0.00015
    unitNomCapacitance = 0.00015
    unitMaxCapacitance = 0.00015
}

Layer "Via4" {
    layerNumber = 9
    maskName = "via4"
    minWidth = 0.1900
    minSpacing = 0.2200
    unitMinResistance = 0.020000
    unitNomResistance = 0.020000
    unitMaxResistance = 0.020000
}

Layer "Metal5" {
    layerNumber = 10
    maskName = "metal5"
    pitch = 0.4200
    defaultWidth = 0.2000
    minWidth = 0.2000
    minSpacing = 0.2100
    unitTileName = "CoreSite"
    routingDirection = horizontal
    unitMinResistance = 0.000103
    unitNomResistance = 0.000103
    unitMaxResistance = 0.000103
    unitMinCapacitance = 0.00015
    unitNomCapacitance = 0.00015
    unitMaxCapacitance = 0.00015
}

Layer "TopVia1" {
    layerNumber = 11
    maskName = "via5"
    minWidth = 0.4200
    minSpacing = 0.4200
    unitMinResistance = 0.004000
    unitNomResistance = 0.004000
    unitMaxResistance = 0.004000
}

Layer "TopMetal1" {
    layerNumber = 12
    maskName = "metal6"
    pitch = 2.2800
    defaultWidth = 1.6400
    minWidth = 1.6400
    minSpacing = 1.6400
    unitTileName = "CoreSite"
    routingDirection = vertical
    unitMinResistance = 0.000021
    unitNomResistance = 0.000021
    unitMaxResistance = 0.000021
    unitMinCapacitance = 0.00015
    unitNomCapacitance = 0.00015
    unitMaxCapacitance = 0.00015
}

Layer "TopVia2" {
    layerNumber = 13
    maskName = "via6"
    minWidth = 0.9000
    minSpacing = 1.0600
    unitMinResistance = 0.002200
    unitNomResistance = 0.002200
    unitMaxResistance = 0.002200
}

Layer "TopMetal2" {
    layerNumber = 14
    maskName = "metal7"
    pitch = 4.0000
    defaultWidth = 2.0000
    minWidth = 2.0000
    minSpacing = 2.0000
    unitTileName = "CoreSite"
    routingDirection = horizontal
    unitMinResistance = 0.000015
    unitNomResistance = 0.000015
    unitMaxResistance = 0.000015
    unitMinCapacitance = 0.00015
    unitNomCapacitance = 0.00015
    unitMaxCapacitance = 0.00015
}

ContactCode "Via1_default" {
    contactCodeNumber = 1
    cutLayer = "Via1"
    lowerLayer = "Metal1"
    upperLayer = "Metal2"
    isDefaultContact = 1
    cutWidth = 0.1900
    cutHeight = 0.1900
    upperLayerEncWidth = 0.05
    upperLayerEncHeight = 0.05
    lowerLayerEncWidth = 0.05
    lowerLayerEncHeight = 0.05
    minCutSpacing = 0.2200
    unitMinResistance = 0.020000
    unitNomResistance = 0.020000
    unitMaxResistance = 0.020000
}

ContactCode "Via2_default" {
    contactCodeNumber = 2
    cutLayer = "Via2"
    lowerLayer = "Metal2"
    upperLayer = "Metal3"
    isDefaultContact = 1
    cutWidth = 0.1900
    cutHeight = 0.1900
    upperLayerEncWidth = 0.05
    upperLayerEncHeight = 0.05
    lowerLayerEncWidth = 0.05
    lowerLayerEncHeight = 0.05
    minCutSpacing = 0.2200
    unitMinResistance = 0.020000
    unitNomResistance = 0.020000
    unitMaxResistance = 0.020000
}

ContactCode "Via3_default" {
    contactCodeNumber = 3
    cutLayer = "Via3"
    lowerLayer = "Metal3"
    upperLayer = "Metal4"
    isDefaultContact = 1
    cutWidth = 0.1900
    cutHeight = 0.1900
    upperLayerEncWidth = 0.05
    upperLayerEncHeight = 0.05
    lowerLayerEncWidth = 0.05
    lowerLayerEncHeight = 0.05
    minCutSpacing = 0.2200
    unitMinResistance = 0.000680
    unitNomResistance = 0.000680
    unitMaxResistance = 0.000680
}

ContactCode "Via4_default" {
    contactCodeNumber = 4
    cutLayer = "Via4"
    lowerLayer = "Metal4"
    upperLayer = "Metal5"
    isDefaultContact = 1
    cutWidth = 0.1900
    cutHeight = 0.1900
    upperLayerEncWidth = 0.05
    upperLayerEncHeight = 0.05
    lowerLayerEncWidth = 0.05
    lowerLayerEncHeight = 0.05
    minCutSpacing = 0.2200
    unitMinResistance = 0.020000
    unitNomResistance = 0.020000
    unitMaxResistance = 0.020000
}

ContactCode "TopVia1_default" {
    contactCodeNumber = 5
    cutLayer = "TopVia1"
    lowerLayer = "Metal5"
    upperLayer = "TopMetal1"
    isDefaultContact = 1
    cutWidth = 0.4200
    cutHeight = 0.4200
    upperLayerEncWidth = 0.05
    upperLayerEncHeight = 0.05
    lowerLayerEncWidth = 0.05
    lowerLayerEncHeight = 0.05
    minCutSpacing = 0.4200
    unitMinResistance = 0.004000
    unitNomResistance = 0.004000
    unitMaxResistance = 0.004000
}

ContactCode "TopVia2_default" {
    contactCodeNumber = 6
    cutLayer = "TopVia2"
    lowerLayer = "TopMetal1"
    upperLayer = "TopMetal2"
    isDefaultContact = 1
    cutWidth = 0.9000
    cutHeight = 0.9000
    upperLayerEncWidth = 0.05
    upperLayerEncHeight = 0.05
    lowerLayerEncWidth = 0.05
    lowerLayerEncHeight = 0.05
    minCutSpacing = 1.0600
    unitMinResistance = 0.002200
    unitNomResistance = 0.002200
    unitMaxResistance = 0.002200
}
