def classFactory(iface):
    from .river_flood_plugin import RiverFloodPlugin
    return RiverFloodPlugin(iface)
