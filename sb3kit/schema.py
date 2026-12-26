"""Scratch 3.0 project.json schema metadata, opcode tables, and constants."""

STAGE_WIDTH = 480
STAGE_HEIGHT = 360
STAGE_CENTER_X = 240
STAGE_CENTER_Y = 180

DEFAULT_META = {
    "semver": "3.0.0",
    "vm": "0.2.0",
    "agent": "sb3kit",
}

VALID_ROTATION_STYLES = ("all around", "left-right", "don't rotate")

# Input types
INPUT_SHADOW = 1          # Shadow only (no block covering it)
INPUT_NO_SHADOW = 2       # Reporter/statement block with no shadow
INPUT_OBSCURED_SHADOW = 3 # Reporter block covering a shadow

# Primitive subtypes
SUB_NUMBER = 4
SUB_POS_NUMBER = 5
SUB_POS_INTEGER = 6
SUB_INTEGER = 7
SUB_ANGLE = 8
SUB_COLOR = 9
SUB_STRING = 10
SUB_BROADCAST = 11
SUB_VARIABLE = 12
SUB_LIST = 13

# Inputs that MUST have type 2 (no shadow) in Scratch 3.0
NO_SHADOW_INPUTS = frozenset({"SUBSTACK", "SUBSTACK2", "CONDITION"})

# Extension opcode prefix -> extension ID
EXTENSION_PREFIXES = {
    "pen_": "pen",
    "music_": "music",
    "text2speech_": "text2speech",
    "translate_": "translate",
    "videoSensing_": "videoSensing",
    "makeymakey_": "makeymakey",
    "microbit_": "microbit",
    "ev3_": "ev3",
    "wedo2_": "wedo2",
    "gdxfor_": "gdxfor",
    "boost_": "boost",
}

# Shadow menu opcodes: opcode -> field name
SHADOW_MENU_OPCODES = {
    "looks_costume": "COSTUME",
    "looks_backdrops": "BACKDROP",
    "sound_sounds_menu": "SOUND_MENU",
    "sensing_keyoptions": "KEY_OPTION",
    "sensing_touchingobjectmenu": "TOUCHINGOBJECTMENU",
    "control_create_clone_of_menu": "CLONE_OPTION",
    "motion_goto_menu": "TO",
    "motion_glideto_menu": "TO",
    "motion_pointtowards_menu": "TOWARDS",
    "sensing_distancetomenu": "DISTANCETOMENU",
    "sensing_of_object_menu": "OBJECT",
    "pen_menu_colorParam": "colorParam",
    "music_menu_DRUM": "DRUM",
    "music_menu_INSTRUMENT": "INSTRUMENT",
}

# (host_opcode, input_name) -> (menu_opcode, menu_field)
INPUT_SHADOW_MENUS = {
    ("looks_switchcostumeto", "COSTUME"): ("looks_costume", "COSTUME"),
    ("looks_switchbackdropto", "BACKDROP"): ("looks_backdrops", "BACKDROP"),
    ("looks_switchbackdroptoandwait", "BACKDROP"): ("looks_backdrops", "BACKDROP"),
    ("sound_play", "SOUND_MENU"): ("sound_sounds_menu", "SOUND_MENU"),
    ("sound_playuntildone", "SOUND_MENU"): ("sound_sounds_menu", "SOUND_MENU"),
    ("sensing_keypressed", "KEY_OPTION"): ("sensing_keyoptions", "KEY_OPTION"),
    ("sensing_touchingobject", "TOUCHINGOBJECTMENU"): ("sensing_touchingobjectmenu", "TOUCHINGOBJECTMENU"),
    ("control_create_clone_of", "CLONE_OPTION"): ("control_create_clone_of_menu", "CLONE_OPTION"),
    ("motion_goto", "TO"): ("motion_goto_menu", "TO"),
    ("motion_glideto", "TO"): ("motion_glideto_menu", "TO"),
    ("motion_pointtowards", "TOWARDS"): ("motion_pointtowards_menu", "TOWARDS"),
    ("sensing_distanceto", "DISTANCETOMENU"): ("sensing_distancetomenu", "DISTANCETOMENU"),
    ("sensing_of", "OBJECT"): ("sensing_of_object_menu", "OBJECT"),
    ("pen_changePenColorParamBy", "COLOR_PARAM"): ("pen_menu_colorParam", "colorParam"),
    ("pen_setPenColorParamTo", "COLOR_PARAM"): ("pen_menu_colorParam", "colorParam"),
    ("music_playDrumForBeats", "DRUM"): ("music_menu_DRUM", "DRUM"),
    ("music_setInstrument", "INSTRUMENT"): ("music_menu_INSTRUMENT", "INSTRUMENT"),
}

# All known shadow-only opcodes (includes prototype & arg reporters)
SHADOW_CAPABLE_OPCODES = frozenset(SHADOW_MENU_OPCODES.keys()) | frozenset({
    "procedures_prototype",
    "argument_reporter_string_number",
    "argument_reporter_boolean",
})

# Default literal subtype per (opcode, input_name) when compiling raw Python values
INPUT_DEFAULT_SUBTYPE = {
    ("motion_movesteps", "STEPS"): SUB_NUMBER,
    ("motion_turnright", "DEGREES"): SUB_NUMBER,
    ("motion_turnleft", "DEGREES"): SUB_NUMBER,
    ("motion_gotoxy", "X"): SUB_NUMBER,
    ("motion_gotoxy", "Y"): SUB_NUMBER,
    ("motion_glidesecstoxy", "SECS"): SUB_NUMBER,
    ("motion_glidesecstoxy", "X"): SUB_NUMBER,
    ("motion_glidesecstoxy", "Y"): SUB_NUMBER,
    ("motion_glideto", "SECS"): SUB_NUMBER,
    ("motion_pointindirection", "DIRECTION"): SUB_ANGLE,
    ("motion_changexby", "DX"): SUB_NUMBER,
    ("motion_setx", "X"): SUB_NUMBER,
    ("motion_changeyby", "DY"): SUB_NUMBER,
    ("motion_sety", "Y"): SUB_NUMBER,
    ("looks_sayforsecs", "MESSAGE"): SUB_STRING,
    ("looks_sayforsecs", "SECS"): SUB_NUMBER,
    ("looks_say", "MESSAGE"): SUB_STRING,
    ("looks_thinkforsecs", "MESSAGE"): SUB_STRING,
    ("looks_thinkforsecs", "SECS"): SUB_NUMBER,
    ("looks_think", "MESSAGE"): SUB_STRING,
    ("looks_changesizeby", "CHANGE"): SUB_NUMBER,
    ("looks_setsizeto", "SIZE"): SUB_NUMBER,
    ("looks_changeeffectby", "CHANGE"): SUB_NUMBER,
    ("looks_seteffectto", "VALUE"): SUB_NUMBER,
    ("looks_goforwardbackwardlayers", "NUM"): SUB_INTEGER,
    ("sound_changeeffectby", "VALUE"): SUB_NUMBER,
    ("sound_seteffectto", "VALUE"): SUB_NUMBER,
    ("sound_changevolumeby", "VOLUME"): SUB_NUMBER,
    ("sound_setvolumeto", "VOLUME"): SUB_NUMBER,
    ("event_whengreaterthan", "VALUE"): SUB_NUMBER,
    ("event_broadcast", "BROADCAST_INPUT"): SUB_BROADCAST,
    ("event_broadcastandwait", "BROADCAST_INPUT"): SUB_BROADCAST,
    ("control_wait", "DURATION"): SUB_POS_NUMBER,
    ("control_repeat", "TIMES"): SUB_POS_INTEGER,
    ("sensing_touchingcolor", "COLOR"): SUB_COLOR,
    ("sensing_coloristouchingcolor", "COLOR"): SUB_COLOR,
    ("sensing_coloristouchingcolor", "COLOR2"): SUB_COLOR,
    ("sensing_askandwait", "QUESTION"): SUB_STRING,
    ("operator_add", "NUM1"): SUB_NUMBER,
    ("operator_add", "NUM2"): SUB_NUMBER,
    ("operator_subtract", "NUM1"): SUB_NUMBER,
    ("operator_subtract", "NUM2"): SUB_NUMBER,
    ("operator_multiply", "NUM1"): SUB_NUMBER,
    ("operator_multiply", "NUM2"): SUB_NUMBER,
    ("operator_divide", "NUM1"): SUB_NUMBER,
    ("operator_divide", "NUM2"): SUB_NUMBER,
    ("operator_random", "FROM"): SUB_NUMBER,
    ("operator_random", "TO"): SUB_NUMBER,
    ("operator_gt", "OPERAND1"): SUB_STRING,
    ("operator_gt", "OPERAND2"): SUB_STRING,
    ("operator_lt", "OPERAND1"): SUB_STRING,
    ("operator_lt", "OPERAND2"): SUB_STRING,
    ("operator_equals", "OPERAND1"): SUB_STRING,
    ("operator_equals", "OPERAND2"): SUB_STRING,
    ("operator_join", "STRING1"): SUB_STRING,
    ("operator_join", "STRING2"): SUB_STRING,
    ("operator_letter_of", "LETTER"): SUB_POS_INTEGER,
    ("operator_letter_of", "STRING"): SUB_STRING,
    ("operator_length", "STRING"): SUB_STRING,
    ("operator_contains", "STRING1"): SUB_STRING,
    ("operator_contains", "STRING2"): SUB_STRING,
    ("operator_mod", "NUM1"): SUB_NUMBER,
    ("operator_mod", "NUM2"): SUB_NUMBER,
    ("operator_round", "NUM"): SUB_NUMBER,
    ("operator_mathop", "NUM"): SUB_NUMBER,
    ("data_setvariableto", "VALUE"): SUB_STRING,
    ("data_changevariableby", "VALUE"): SUB_NUMBER,
    ("data_addtolist", "ITEM"): SUB_STRING,
    ("data_deleteoflist", "INDEX"): SUB_INTEGER,
    ("data_insertatlist", "INDEX"): SUB_INTEGER,
    ("data_insertatlist", "ITEM"): SUB_STRING,
    ("data_replaceitemoflist", "INDEX"): SUB_INTEGER,
    ("data_replaceitemoflist", "ITEM"): SUB_STRING,
    ("data_itemoflist", "INDEX"): SUB_INTEGER,
    ("data_itemnumoflist", "ITEM"): SUB_STRING,
    ("data_listcontainsitem", "ITEM"): SUB_STRING,
    ("pen_setPenColorToColor", "COLOR"): SUB_COLOR,
    ("pen_changePenColorParamBy", "VALUE"): SUB_NUMBER,
    ("pen_setPenColorParamTo", "VALUE"): SUB_NUMBER,
    ("pen_changePenSizeBy", "SIZE"): SUB_NUMBER,
    ("pen_setPenSizeTo", "SIZE"): SUB_NUMBER,
    ("music_playDrumForBeats", "BEATS"): SUB_NUMBER,
    ("music_restForBeats", "BEATS"): SUB_NUMBER,
    ("music_playNoteForBeats", "NOTE"): SUB_NUMBER,
    ("music_playNoteForBeats", "BEATS"): SUB_NUMBER,
    ("music_setTempo", "TEMPO"): SUB_NUMBER,
    ("music_changeTempo", "TEMPO"): SUB_NUMBER,
}

# Known valid Scratch 3.0 standard opcodes (for quick lookup/validation)
HAT_OPCODES = frozenset({
    "event_whenflagclicked",
    "event_whenkeypressed",
    "event_whenthisspriteclicked",
    "event_whenstageclicked",
    "event_whenbackdropswitchesto",
    "event_whengreaterthan",
    "event_whenbroadcastreceived",
    "control_start_as_clone",
    "procedures_definition",
})

# Stop options -> mutation.hasnext (MUST be string "true" or "false")
STOP_HASNEXT = {
    "all": "false",
    "this script": "false",
    "other scripts in sprite": "true",
    "other scripts in stage": "true",
}

KNOWN_OPCODES = frozenset({
    # Motion
    "motion_movesteps", "motion_turnright", "motion_turnleft",
    "motion_goto", "motion_goto_menu", "motion_gotoxy",
    "motion_glideto", "motion_glideto_menu", "motion_glidesecstoxy",
    "motion_pointindirection", "motion_pointtowards", "motion_pointtowards_menu",
    "motion_changexby", "motion_setx", "motion_changeyby", "motion_sety",
    "motion_ifonedgebounce", "motion_setrotationstyle",
    "motion_xposition", "motion_yposition", "motion_direction",
    # Looks
    "looks_sayforsecs", "looks_say", "looks_thinkforsecs", "looks_think",
    "looks_switchcostumeto", "looks_costume", "looks_nextcostume",
    "looks_switchbackdropto", "looks_switchbackdroptoandwait", "looks_backdrops", "looks_nextbackdrop",
    "looks_changesizeby", "looks_setsizeto",
    "looks_changeeffectby", "looks_seteffectto", "looks_cleargraphiceffects",
    "looks_show", "looks_hide",
    "looks_gotofrontback", "looks_goforwardbackwardlayers",
    "looks_costumenumbername", "looks_backdropnumbername", "looks_size",
    # Sound
    "sound_playuntildone", "sound_play", "sound_sounds_menu", "sound_stopallsounds",
    "sound_changeeffectby", "sound_seteffectto", "sound_cleareffects",
    "sound_changevolumeby", "sound_setvolumeto", "sound_volume",
    # Events
    "event_whenflagclicked", "event_whenkeypressed", "event_whenthisspriteclicked",
    "event_whenstageclicked", "event_whenbackdropswitchesto", "event_whengreaterthan",
    "event_whenbroadcastreceived", "event_broadcast", "event_broadcastandwait",
    # Control
    "control_wait", "control_repeat", "control_forever", "control_if", "control_if_else",
    "control_wait_until", "control_repeat_until", "control_stop",
    "control_start_as_clone", "control_create_clone_of", "control_create_clone_of_menu",
    "control_delete_this_clone",
    # Sensing
    "sensing_touchingobject", "sensing_touchingobjectmenu",
    "sensing_touchingcolor", "sensing_coloristouchingcolor",
    "sensing_distanceto", "sensing_distancetomenu",
    "sensing_askandwait", "sensing_answer",
    "sensing_keypressed", "sensing_keyoptions",
    "sensing_mousedown", "sensing_mousex", "sensing_mousey",
    "sensing_setdragmode", "sensing_loudness",
    "sensing_timer", "sensing_resettimer",
    "sensing_of", "sensing_of_object_menu",
    "sensing_current", "sensing_dayssince2000", "sensing_username",
    # Operators
    "operator_add", "operator_subtract", "operator_multiply", "operator_divide",
    "operator_random", "operator_gt", "operator_lt", "operator_equals",
    "operator_and", "operator_or", "operator_not",
    "operator_join", "operator_letter_of", "operator_length", "operator_contains",
    "operator_mod", "operator_round", "operator_mathop",
    # Data
    "data_variable", "data_setvariableto", "data_changevariableby",
    "data_showvariable", "data_hidevariable",
    "data_listcontents", "data_addtolist", "data_deleteoflist", "data_deletealloflist",
    "data_insertatlist", "data_replaceitemoflist", "data_itemoflist",
    "data_itemnumoflist", "data_lengthoflist", "data_listcontainsitem",
    "data_showlist", "data_hidelist",
    # Procedures
    "procedures_definition", "procedures_prototype", "procedures_call",
    "argument_reporter_string_number", "argument_reporter_boolean",
    # Pen
    "pen_clear", "pen_stamp", "pen_penDown", "pen_penUp",
    "pen_setPenColorToColor", "pen_changePenColorParamBy", "pen_setPenColorParamTo",
    "pen_menu_colorParam", "pen_changePenSizeBy", "pen_setPenSizeTo",
    # Music
    "music_playDrumForBeats", "music_menu_DRUM", "music_restForBeats",
    "music_playNoteForBeats", "music_setInstrument", "music_menu_INSTRUMENT",
    "music_setTempo", "music_changeTempo", "music_getTempo",
})


def required_extension(opcode: str) -> str | None:
    """Return the Scratch extension ID required for an opcode, or None."""
    for prefix, ext in EXTENSION_PREFIXES.items():
        if opcode.startswith(prefix):
            return ext
    return None


def default_subtype(opcode: str, input_name: str, value) -> int:
    """Choose the best Scratch primitive subtype for a literal Python value."""
    sub = INPUT_DEFAULT_SUBTYPE.get((opcode, input_name))
    if sub is not None:
        return sub
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return SUB_NUMBER
    return SUB_STRING
