#!/usr/bin/env python3
"""
Applies the project's data-only bugfix mod without ever distributing a
copy of Objects in Space's own copyrighted asset files.

Every fix below is expressed as an exact single-line replacement, not a
bundled full file. At install time, this script reads the line straight
out of the user's own installed copy of the affected file, verifies it
matches byte-for-byte what's expected (same discipline as the exe
patches in ois_patcher.py -- wrong game version or an already-modified
file causes that file's fix to be skipped with a warning, never
guessed at), and writes only the corrected result into the game's own
mod-loader folder. The copyrighted game content itself never leaves
the user's machine or appears in this repository.

FIXES (plus the generated spelling/grammar table in text_fixes.py, merged in below)
maps each affected asset filename to a list of
(expected_occurrence_count, old_line, new_line) tuples. A count other
than 1 means the same line legitimately repeats verbatim elsewhere in
the file (e.g. several near-identical character entries) -- every
occurrence gets the same fix, and the count itself is part of the
verification (wrong count means the file doesn't match what this was
built against).
"""
import shutil
from pathlib import Path

FIXES = {
    # BUG-001: a literal typo in an include directive orphaned an entire
    # co-op scenario.
        # Cassandra docking permission typo fix
    "ui_cassandra.txt": [
        (1,
         "    text=7,21,180,134,`7Permission is required undock your utility shuttle from the Cassandra.,NONE,!OWES_MONEY_TO_DOCKED_STATION",
         "    text=7,21,180,134,`7Permission is required to undock your utility shuttle from the Cassandra.,NONE,!OWES_MONEY_TO_DOCKED_STATION"),
    ],

        # Lester F Ward transit bug fix (Game breaking loop)
    "lfw_lesterfward3.txt": [
        (1,
         "req=!lfw_lesterfwradconv3done",
         "req=!lfw_lesterfwardconv3done"),
    ],

    # BUG-0xx: the station weapons terminal ("Welcome to <station> Weapons
    # Terminal") draws its 42x24 text grid 6 units below the middle of the
    # screen, which assumes a screen at least 204 units tall.  It was given
    # 256x192, so the bottom row (the blue status bar with your balance) was
    # cut in half.  272x204 keeps the 4:3 shape of the monitor.
    "x8_corridor.txt": [
        (1, "screenwidth=256", "screenwidth=272"),
        (1, "screenheight=192", "screenheight=204"),
    ],

    # The first view of the starbase trading room starts so far to the right
    # that the Commerce Link (contracts) monitor on the left wall is half out
    # of frame, though it can still be clicked.  Move the room camera left.
    "x8_bazaar.txt": [
        (1, "\tcameraposx=647", "\tcameraposx=585"),
    ],

    "scenarios.txt": [
        (1,
         "include coop_escort_3.txtX",
         "include coop_escort_3.txt"),
    ],

    # BUG-002: several background-NPC data files listed a hairstyle after
    # a helmet/fez/headscarf in the same body slot -- the game's own
    # clash-check already correctly rejects the second item, so these
    # tokens were already dead (never rendered), just noisy in the log.
    "cha_akihasagawa.txt": [
        (1,
         "additions=HighLifeShirt:0,HighLife2Pants:0,ReadingGlasses:0,Fez:0,HairFullSwish:0",
         "additions=HighLifeShirt:0,HighLife2Pants:0,ReadingGlasses:0,Fez:0"),
    ],
    "cha_bud.txt": [
        (1,
         "additions=MilitaryFlightJacket:0,MilitaryArmouredPants:0,RoundGlasses:0,Fez:0,HairFullSwish:0,BikerMoustache:0",
         "additions=MilitaryFlightJacket:0,MilitaryArmouredPants:0,RoundGlasses:0,Fez:0,BikerMoustache:0"),
    ],
    "cha_grandpa.txt": [
        (1,
         "additions=FezShirt:0,HighLifePants:0,RoundGlasses:0,Fez:0,HairCostanza:0,ChineseMoustache:0",
         "additions=FezShirt:0,HighLifePants:0,RoundGlasses:0,Fez:0,ChineseMoustache:0"),
    ],
    "cha_hillarytemkin.txt": [
        (1,
         "\tadditions=RockSuitJacket:0,HighLifePants:0,RoundGlasses:0,Fez:0,HairCostanza:0,LongMoustache:0",
         "\tadditions=RockSuitJacket:0,HighLifePants:0,RoundGlasses:0,Fez:0,LongMoustache:0"),
    ],
    "cha_kylevavos.txt": [
        (1,
         "additions=RoyaltyShirt:0,JockPants:0,TracerGoggles:0,Fez:0,HairLongFlowy2:0",
         "additions=RoyaltyShirt:0,JockPants:0,TracerGoggles:0,Fez:0"),
    ],
    "cha_leonmilitaryofficial.txt": [
        (1,
         "additions=MilitaryFlightJacket:2,MilitaryArmouredPants:2,MilitaryHelmet_A:2,HairCostanza:0,ChineseMoustache:0",
         "additions=MilitaryFlightJacket:2,MilitaryArmouredPants:2,MilitaryHelmet_A:2,ChineseMoustache:0"),
    ],
    "cha_merchant.txt": [
        (1,
         "\tadditions=DesertShirt:0,GrifterPants:1,TracerGoggles:0,Fez:0,HairSideSwishL:0,ChineseMoustache:0",
         "\tadditions=DesertShirt:0,GrifterPants:1,TracerGoggles:0,Fez:0,ChineseMoustache:0"),
    ],
    "cha_parssusauthority.txt": [
        (1,
         "\tadditions=MilitaryArmouredTop:1,MilitaryArmouredPants:1,MilitaryHelmet_A:1,HairSpikeyLong:0",
         "\tadditions=MilitaryArmouredTop:1,MilitaryArmouredPants:1,MilitaryHelmet_A:1"),
        (18,
         "\tadditions=MilitaryArmouredTop:1,MilitaryArmouredPants:1,MilitaryHelmet_A:1,HairFullSwish:0",
         "\tadditions=MilitaryArmouredTop:1,MilitaryArmouredPants:1,MilitaryHelmet_A:1"),
    ],
    "cha_pilot.txt": [
        (1,
         "\tadditions=HighLife2Shirt:0,GrifterPants:1,TracerGoggles:0,MilitaryHelmet_A:4,HairSideSwishL:0,LongBushyBeard:0",
         "\tadditions=HighLife2Shirt:0,GrifterPants:1,TracerGoggles:0,MilitaryHelmet_A:4,LongBushyBeard:0"),
        (1,
         "\tadditions=WanderersCoat:0,GrifterPants:1,TracerGoggles:0,MilitaryHelmet_B:4,HairSideSwishL:0,LongChinstrapBeard:0",
         "\tadditions=WanderersCoat:0,GrifterPants:1,TracerGoggles:0,MilitaryHelmet_B:4,LongChinstrapBeard:0"),
        (1,
         "\tadditions=ScientistCoat:0,GrifterPants:1,TracerGoggles:0,DesertHeadscarf:0,HairPonytail:0,SoupMoustache:0",
         "\tadditions=ScientistCoat:0,GrifterPants:1,TracerGoggles:0,DesertHeadscarf:0,SoupMoustache:0"),
    ],
    "cha_poorcitizen.txt": [
        (1,
         "\tadditions=HighLife2Shirt:2,DesertPants:0,DesertHeadscarf:0,HairLongFlowy4:0",
         "\tadditions=HighLife2Shirt:2,DesertPants:0,DesertHeadscarf:0"),
    ],
    "cha_shengxu.txt": [
        (1,
         "additions=HighLife2Shirt:0,HighLife2Pants:0,Neckbrace:0,Fez:0,HairCostanza:0,ChineseMoustache:0",
         "additions=HighLife2Shirt:0,HighLife2Pants:0,Neckbrace:0,Fez:0,ChineseMoustache:0"),
    ],
    "cha_sylviagarcia.txt": [
        (1,
         "additions=RoyaltyShirt:0,ScientistPants:0,Fez:0,HairLongFlowy:0",
         "additions=RoyaltyShirt:0,ScientistPants:0,Fez:0"),
    ],
    "cha_uniformedguard.txt": [
        (1,
         "additions=MilitaryArmouredTop:1,MilitaryArmouredPants:1,MilitaryHelmet_A:1,HairCostanza:0",
         "additions=MilitaryArmouredTop:1,MilitaryArmouredPants:1,MilitaryHelmet_A:1"),
    ],

    # BUG-010: a one-field typo in this addition's own definition shifted
    # every value after it, breaking its mesh lookup.
    "characterclasses.txt": [
        (1,
         "    addition=LongChinstrapBeard,head,face,face,,true",
         "    addition=LongChinstrapBeard,true,head,face,,true"),
    ],

    # BUG-016: GRA 5's stealth/lowpoweruse configuration arrays had all 8
    # of the module's original component slots wiped to -1 (only the 2
    # slots unique to GRA 5, added when it was extended from the simpler
    # 8-slot GRA design, kept real values) -- an authoring gap from that
    # extension. A GRA 5 that rolls Stealth or Low Power Use condition in
    # a shop installs with only 2 of 10 components: non-functioning and
    # unsellable. Corrected values verified against real component stats
    # (powermodifier/emissionsmodifier) and manufacturer lore, not just
    # copied from GRA's own working lines -- GRA's own picks checked out,
    # but GRA 5's *already-populated* trailing stealth value (53, a
    # Ventarii/"durability" part matching its own defence tier) was a
    # second, independent mistake, corrected here to 54 (Elander, the
    # genuine lowest-emissions part in that family).
    "modules_arms.txt": [
        (1,
         "configuration=stealth,-1,-1,-1,-1,-1,-1,-1,-1,35,53\n",
         "configuration=stealth,24,35,-1,-1,-1,54,-1,-1,35,54\n"),
        (1,
         "configuration=lowpoweruse,-1,-1,-1,-1,-1,-1,-1,-1,33,52\n",
         "configuration=lowpoweruse,22,33,-1,-1,-1,52,-1,-1,33,52\n"),
    ],

    # BUG-017: 6 of 9 LADAR modules have a configuration= array one
    # element longer than the module's own compinterfaces.txt slot count
    # -- every quality tier carries an extra id from the "burner"
    # component family (100-103) with no matching UI slot anywhere in
    # that module's interface definition. The client places components
    # by array index directly into its slot list with no adjustment for
    # the extra element, so every real component from the second slot
    # onward renders one position off from its actual declared classtype,
    # and the final real component has no valid slot at all and never
    # appears. Fix: drop the stray leading value from every tier so the
    # array length matches the module's real slot count again.
    # tblb40 has a messier version of the same defect -- it's not just
    # one extra value, it's also short a real shp1 slot's worth of data
    # (3 shp1 values in the array where the UI declares 4) -- so its fix
    # both drops the leading value and restores the missing 4th value,
    # matching the pattern the other 3 known shp1 values in each tier
    # already establish (stealth's partial reduction -- 2 active, 1 empty
    # -- extended to a clean 2-of-4 rather than left ambiguous).
    "modules_ladar.txt": [
        (1,
         "configuration=new,100,80,80,20,40,40,70,50,70\n",
         "configuration=new,80,80,20,40,40,50,70,50\n"),
        (1,
         "configuration=stealth,103,-1,80,24,44,44,-1,-1,71\n",
         "configuration=stealth,-1,80,24,44,44,-1,-1,54\n"),
        (1,
         "configuration=lowpoweruse,103,-1,81,22,43,43,-1,-1,72\n",
         "configuration=lowpoweruse,-1,81,22,43,43,-1,-1,52\n"),
        (1,
         "configuration=boost,102,-1,80,22,43,43,-1,-1,70\n",
         "configuration=boost,-1,80,22,43,43,-1,-1,52\n"),
        (1,
         "configuration=defence,101,83,83,23,43,43,73,53,73\n",
         "configuration=defence,83,83,23,43,43,53,73,53\n"),

        (1,
         "configuration=new,100,80,80,20,50,70,50,30,30\n",
         "configuration=new,80,80,20,50,70,50,30,30\n"),
        (1,
         "configuration=stealth,103,-1,80,-1,-1,71,54,35,35\n",
         "configuration=stealth,-1,80,-1,-1,71,54,35,35\n"),
        (1,
         "configuration=lowpoweruse,103,-1,81,-1,-1,72,52,33,33\n",
         "configuration=lowpoweruse,-1,81,-1,-1,72,52,33,33\n"),
        (1,
         "configuration=boost,102,-1,80,-1,-1,70,52,33,33\n",
         "configuration=boost,-1,80,-1,-1,70,52,33,33\n"),
        (1,
         "configuration=defence,101,83,83,23,53,73,53,34,34\n",
         "configuration=defence,83,83,23,53,73,53,34,34\n"),

        (1,
         "configuration=new,100,80,80,20,50,70,50,30,30,20\n",
         "configuration=new,80,80,20,50,70,50,30,30,20\n"),
        (1,
         "configuration=stealth,103,-1,-1,-1,-1,71,54,35,35,24\n",
         "configuration=stealth,-1,-1,-1,-1,71,54,35,35,24\n"),
        (1,
         "configuration=lowpoweruse,103,-1,-1,-1,-1,72,52,33,33,22\n",
         "configuration=lowpoweruse,-1,-1,-1,-1,72,52,33,33,22\n"),
        (1,
         "configuration=boost,102,-1,-1,-1,-1,70,52,33,33,22\n",
         "configuration=boost,-1,-1,-1,-1,70,52,33,33,22\n"),
        (1,
         "configuration=defence,101,83,83,23,53,73,53,34,34,23\n",
         "configuration=defence,83,83,23,53,73,53,34,34,23\n"),

        (1,
         "configuration=new,100,80,80,20,50,70,50,30,20,40\n",
         "configuration=new,80,80,20,50,70,50,30,20,40\n"),
        (1,
         "configuration=stealth,103,-1,-1,-1,-1,71,54,35,24,44\n",
         "configuration=stealth,-1,-1,-1,-1,71,54,35,24,44\n"),
        (1,
         "configuration=lowpoweruse,103,-1,-1,-1,-1,72,52,33,22,43\n",
         "configuration=lowpoweruse,-1,-1,-1,-1,72,52,33,22,43\n"),
        (1,
         "configuration=boost,102,-1,-1,-1,-1,70,52,33,22,43\n",
         "configuration=boost,-1,-1,-1,-1,70,52,33,22,43\n"),
        (1,
         "configuration=defence,101,83,83,23,53,73,53,34,23,43\n",
         "configuration=defence,83,83,23,53,73,53,34,23,43\n"),

        (1,
         "configuration=new,100,80,80,20,50,70,50,20,40,40\n",
         "configuration=new,80,80,20,50,70,50,20,40,40\n"),
        (1,
         "configuration=stealth,103,-1,-1,-1,-1,71,54,24,44,44\n",
         "configuration=stealth,-1,-1,-1,-1,71,54,24,44,44\n"),
        (1,
         "configuration=lowpoweruse,103,-1,-1,-1,-1,72,52,22,43,43\n",
         "configuration=lowpoweruse,-1,-1,-1,-1,72,52,22,43,43\n"),
        (1,
         "configuration=boost,102,-1,-1,-1,-1,70,52,22,43,43\n",
         "configuration=boost,-1,-1,-1,-1,70,52,22,43,43\n"),
        (1,
         "configuration=defence,101,83,83,23,53,73,53,23,43,43\n",
         "configuration=defence,83,83,23,53,73,53,23,43,43\n"),

        (1,
         "configuration=new,100,80,80,70,40,40,40,40,30,30,30,30\n",
         "configuration=new,80,80,70,40,40,40,40,30,30,30,30\n"),
        (1,
         "configuration=stealth,103,-1,-1,71,44,44,44,-1,-1,35,35,-1\n",
         "configuration=stealth,-1,-1,71,44,44,44,-1,-1,35,35,-1\n"),
        (1,
         "configuration=lowpoweruse,103,-1,-1,72,43,43,43,-1,-1,33,33,-1\n",
         "configuration=lowpoweruse,-1,-1,72,43,43,43,-1,-1,33,33,-1\n"),
        (1,
         "configuration=boost,102,-1,-1,70,43,43,43,-1,-1,33,33,-1\n",
         "configuration=boost,-1,-1,70,43,43,43,-1,-1,33,33,-1\n"),
        (1,
         "configuration=defence,101,83,83,73,43,43,43,43,34,34,34,34\n",
         "configuration=defence,83,83,73,43,43,43,43,34,34,34,34\n"),

        (1,
         "configuration=new,100,80,80,20,50,70,50,20,40,40,40\n",
         "configuration=new,80,80,20,50,70,50,20,40,40,40,40\n"),
        (1,
         "configuration=stealth,103,-1,-1,-1,-1,71,54,24,44,44,-1\n",
         "configuration=stealth,-1,-1,-1,-1,71,54,24,44,44,-1,-1\n"),
        (1,
         "configuration=lowpoweruse,103,-1,-1,-1,-1,72,52,22,43,43,43\n",
         "configuration=lowpoweruse,-1,-1,-1,-1,72,52,22,43,43,43,43\n"),
        (1,
         "configuration=boost,102,-1,-1,-1,-1,70,52,22,43,43,43\n",
         "configuration=boost,-1,-1,-1,-1,70,52,22,43,43,43,43\n"),
        (1,
         "configuration=defence,101,83,83,23,53,73,53,23,43,43,43\n",
         "configuration=defence,83,83,23,53,73,53,23,43,43,43,43\n"),

        # BUG-018: mkxladara2 and mkxladarat are the only 2 module ids in
        # the entire game at exactly 10 characters. The network protocol
        # that syncs an equipped module to a connecting client copies the
        # identifier into a fixed 10-byte packet field via a safe-copy
        # helper that truncates to fit rather than overflow -- correct
        # behaviour for that helper, but the resulting mangled identifier
        # ("mkxlad...") then fails to resolve to any real module on the
        # receiving end, and nothing checks for that failure before
        # dereferencing the (null) result: a hard, 100%-reproducible
        # client crash on connect. Renaming both ids to 9 characters or
        # fewer (matched below in compinterfaces.txt) avoids the overflow
        # entirely -- neither id is referenced anywhere else in the
        # game's data.
        (1, "id=mkxladara2", "id=mkxladr2"),
        (1, "id=mkxladarat", "id=mkxladrt"),
    ],

    # BUG-018 (see modules_ladar.txt above): compinterfaces.txt's own
    # copy of each id must match the rename exactly, or the renamed
    # module loses its wiring-diagram/repair-screen definition.
    "compinterfaces.txt": [
        (1, "\tid=mkxladara2", "\tid=mkxladr2"),
        (1, "\tid=mkxladarat", "\tid=mkxladrt"),
        # The M2-SNS repair schematic: the line to the upper right shield chip started at (200,130), empty
        # space under the relay, instead of at the cluster at (200,70), so it hung in mid-air.  The M1-SNS, which
        # this layout was copied from, has (200,70).
        (1, "line=200,130,240,90,2", "line=200,70,240,90,2"),
    ],

    # Issue #50: the Remora-only modules (remorareact, remorasensor) live in modules_npc.txt.  The shop stock
    # generator (TradeLocation::addRandomModules) only picks module classes whose basevalue is at least 1, and the
    # Remora RCS (AP-RCS1) has basevalue=2505, so it could turn up in shops, cheap and better than the shop RCS
    # units.  Set to 0 so the module stays on the Remora but is never stocked.  (Restored: this entry was dropped
    # by a later clean-up although the 0.4.0 changelog still listed it.)
    "modules_npc.txt": [
        (1, "    basevalue=2505\n", "    basevalue=0\n"),
    ],

    # The mechanic's Modules page prints its status text in a 146 x 199 pane that starts at y=57, and the Buy/Sell
    # Module button sat at y=209.  With a long stat list plus "No free <slot> slot for module." and "Cannot afford this
    # module." (which wraps to two lines) the text ran under the button.  The button moves to y=221, the row the Pods page's
    # Sell Pod and the Repair button already use.
    "ui_x7.txt": [
        (1, "    button=208,209,72,`%Buy Module,MECHANIC_MODULETRANSACTION,MECHANIC_CAN_BUY_MODULE",
            "    button=208,221,72,`%Buy Module,MECHANIC_MODULETRANSACTION,MECHANIC_CAN_BUY_MODULE"),
        (1, "    greyedbutton=208,209,72,Buy Module,NONE,MECHANIC_CANNOT_BUY_MODULE",
            "    greyedbutton=208,221,72,Buy Module,NONE,MECHANIC_CANNOT_BUY_MODULE"),
        (1, "    button=208,209,72,`%Sell Module,MECHANIC_MODULETRANSACTION,MECHANIC_CAN_SELL_MODULE",
            "    button=208,221,72,`%Sell Module,MECHANIC_MODULETRANSACTION,MECHANIC_CAN_SELL_MODULE"),
        (1, "    greyedbutton=208,209,72,Sell Module,NONE,MECHANIC_CANNOT_SELL_MODULE",
            "    greyedbutton=208,221,72,Sell Module,NONE,MECHANIC_CANNOT_SELL_MODULE"),
    ],


    # BUG-036 (GitHub issue #25): on the Enceladus, the airlock door
    # buttons' invisible click boxes (ColliderCube children with
    # collider=true, which the loader positions absolutely) sit too low.
    # The lower box stops at y=362.51 but the lower button's round plate
    # reaches 363.31, and the upper box starts at 363.43, so the top of the
    # lower button misses or hits the upper ("Inner") button. The boxes
    # are already centred horizontally on the plates (x ~548.7); only y is
    # wrong. Each box's y is moved to its button's centre (first location
    # + the Shuttle_Button_AirlockInner.obj vertex centre 77.0894, within
    # 0.4 of the plate centres), which puts the boundary between the two
    # boxes at the midpoint of the gap between the plates. Sizes unchanged.
    # The newline is included because the count/replace below are
    # substring-based.
    "enceladus_airlock.txt": [
        (1, "\tlocationy=368.3\n", "\tlocationy=369.3894\n"),
        (1, "\tlocationy=358\n", "\tlocationy=359.7894\n"),
    ],
    # BUG-037 (GitHub issue #26): the Enceladus's Dock Con screen puts its
    # Undock button at x=128, 30px left of every other button on the same
    # 256x192 screen (its own JUMP / Pay Fee buttons directly above sit at
    # x=158, width 80) and of the Ceres/Proxima Undock button (x=158). It
    # looks like a 158 -> 128 typo; the fix restores x=158 so it lines up
    # with the button above it. Width and colour code are the Enceladus's own
    # and stay unchanged.
    "ui_enceladus.txt": [
        # Sensors AUTO button.  The commands SENSOR_SET_AUTO / SENSOR_UNSET_AUTO and the state SENSORS_AUTO are in the
        # exe (while on, the sensor screen keeps the most dangerous contact selected), but the UI lines were commented
        # out (and sat on top of the LADAR button).  Now live, right of LADAR at x=101.
        (1,
         "#button=65,143,30,`$AUTO,SENSOR_UNSET_AUTO,SENSORS_AUTO\n#button=65,143,30,`8AUTO,SENSOR_SET_AUTO,!SENSORS_AUTO\n",
         "    button=101,143,30,`$AUTO,SENSOR_UNSET_AUTO,SENSORS_AUTO,tooltip=Keep the most dangerous contact selected\n    button=101,143,30,`8AUTO,SENSOR_SET_AUTO,!SENSORS_AUTO,tooltip=Keep the most dangerous contact selected\n"),
        (1,
         "    button=128,170,80,`!Undock,UNDOCK,CAN_UNDOCK\n",
         "    button=158,170,80,`!Undock,UNDOCK,CAN_UNDOCK\n"),
        # Depot buttons (Repair Systems / Repair Hull / Buy CM / Buy Torpedo).  The Ceres and Proxima docking
        # screen already has them; the Enceladus never got them, so docked at a depot it could do nothing.
        # Same place as on the Ceres, 80 wide so they clear the JUMP and Undock buttons below.
        (1,
         "    data=3,60,250,48,JUMPGATE_STATE,IS_DOCKED_WITH_JUMPGATE\n",
         "    data=3,60,250,48,JUMPGATE_STATE,IS_DOCKED_WITH_JUMPGATE\n"
         "\n    data=3,60,250,48,DEPOT_STATE,IS_DOCKED_WITH_DEPOT\n"
         "\n    button=158,110,80,`$REPAIR SYSTEMS,REPAIR_MODULES_AT_DEPOT,CAN_REPAIR_MODULES_AT_DEPOT"
         "\n    greyedbutton=158,110,80,REPAIR SYSTEMS,NONE,CANNOT_REPAIR_MODULES_AT_DEPOT"
         "\n    button=158,122,80,`$REPAIR HULL,REPAIR_HULL_AT_DEPOT,CAN_REPAIR_HULL_AT_DEPOT"
         "\n    greyedbutton=158,122,80,REPAIR HULL,NONE,CANNOT_REPAIR_HULL_AT_DEPOT"
         "\n    button=158,134,80,`$BUY CM,BUY_CM_AT_DEPOT,CAN_BUY_CM_AT_DEPOT"
         "\n    greyedbutton=158,134,80,BUY CM,NONE,CANNOT_BUY_CM_AT_DEPOT"
         "\n    button=158,146,80,`$BUY TORPEDO,REARM_AT_DEPOT,CAN_REARM_AT_DEPOT"
         "\n    greyedbutton=158,146,80,BUY TORPEDO,NONE,CANNOT_REARM_AT_DEPOT\n"),
        # The Helm Control and Orbital tabs of this console carry `linkto=helm`, which is what shows the
        # damage static / offline state of the module; the Weapons and Cargo tabs of the same console had
        # no link (the Weapons one is a commented-out `#linkto=weapon`), so they never showed any damage.
        # Linked to the helm like the other tabs.
        (1,
         "    tabname=Weapons\n    width=256\n    height=192\n#linkto=weapon\n",
         "    tabname=Weapons\n    width=256\n    height=192\n#linkto=weapon\n    linkto=helm\n"),
        (1,
         "    tabname=Cargo\n    width=256\n    height=192\n",
         "    tabname=Cargo\n    width=256\n    height=192\n    linkto=helm\n"),
    ],

    # The Infopedia article list (4:3 and 16:9 screens) is 238 / 268 units tall but its rows are 8 units high
    # and start 2 units down, so the last row is cut in half at the bottom (the next entry's top edge shows
    # under "Point Defence Lasers").  Trimmed to a whole number of rows plus one unit of margin, so the last
    # row no longer touches the frame: 29 rows (4:3) and 32 rows (16:9).  The article text pane next to it is
    # shortened the same way, so its last line stops above the bottom edge.
    "ui.txt": [
        (1,
         "    selecttray=1,1,162,238,INFOPEDIA_ARTICLES\n",
         "    selecttray=1,1,162,235,INFOPEDIA_ARTICLES\n"),
        (1,
         "    selecttray=1,1,162,268,INFOPEDIA_ARTICLES\n",
         "    selecttray=1,1,162,259,INFOPEDIA_ARTICLES\n"),
        (1,
         "    textfield=164,1,154,238,INFOPEDIA_ARTICLE_CONTENT\n",
         "    textfield=164,1,154,227,INFOPEDIA_ARTICLE_CONTENT\n"),
        (1,
         "    textfield=164,1,314,268,INFOPEDIA_ARTICLE_CONTENT\n",
         "    textfield=164,1,314,259,INFOPEDIA_ARTICLE_CONTENT\n"),
    ],

    # Same for Ceres (also used by the Proxima's console) and Remora: their Weapons / Cargo tabs show the
    # damage static of the helm like the other tabs of the console.
    "ui_ceres.txt": [
        # Sensors AUTO button.  The commands SENSOR_SET_AUTO / SENSOR_UNSET_AUTO and the state SENSORS_AUTO are in the
        # exe (while on, the sensor screen keeps the most dangerous contact selected), but the UI lines were commented
        # out (and sat inside the waveform display).  Now live, right of LADAR at x=101.
        (1,
         "#button=65,96,30,`$AUTO,SENSOR_UNSET_AUTO,SENSORS_AUTO\n#button=65,96,30,`8AUTO,SENSOR_SET_AUTO,!SENSORS_AUTO\n",
         "    button=101,143,30,`$AUTO,SENSOR_UNSET_AUTO,SENSORS_AUTO,tooltip=Keep the most dangerous contact selected\n    button=101,143,30,`8AUTO,SENSOR_SET_AUTO,!SENSORS_AUTO,tooltip=Keep the most dangerous contact selected\n"),
        (1,
         "    tabname=Cargo\n    width=256\n    height=192\n",
         "    tabname=Cargo\n    width=256\n    height=192\n    linkto=helm\n"),
        (1,
         "    shortname=c_weapons\n    tabname=Weapons\n    width=192\n    height=144\n#linkto=weapon\n",
         "    shortname=c_weapons\n    tabname=Weapons\n    width=192\n    height=144\n#linkto=weapon\n    linkto=helm\n"),
        (1,
         "    shortname=c_weapons2\n    tabname=Weapons\n    width=256\n    height=192\n#linkto=weapon\n",
         "    shortname=c_weapons2\n    tabname=Weapons\n    width=256\n    height=192\n#linkto=weapon\n    linkto=helm\n"),
    ],
    "ui_remora.txt": [
        # Sensors AUTO button.  The commands SENSOR_SET_AUTO / SENSOR_UNSET_AUTO and the state SENSORS_AUTO are in the
        # exe (while on, the sensor screen keeps the most dangerous contact selected), but the UI lines were commented
        # out.  Now live, right of LADAR at x=101.
        (1,
         "#button=65,96,30,`$AUTO,SENSOR_UNSET_AUTO,SENSORS_AUTO\n#button=65,96,30,`8AUTO,SENSOR_SET_AUTO,!SENSORS_AUTO\n",
         "    button=101,96,30,`$AUTO,SENSOR_UNSET_AUTO,SENSORS_AUTO,tooltip=Keep the most dangerous contact selected\n    button=101,96,30,`8AUTO,SENSOR_SET_AUTO,!SENSORS_AUTO,tooltip=Keep the most dangerous contact selected\n"),
        (1,
         "    tabname=Cargo\n    width=256\n    height=192\n",
         "    tabname=Cargo\n    width=256\n    height=192\n    linkto=helm\n"),
    ],
    "ui_mainmenu.txt": [
        # Remove the dead Send Analytics checkbox (sendanalytics has no network endpoint in ois.exe),
        # shift the 4 remaining checkboxes up by 14px, and expose Name + Skip Intro / Always Show Menu /
        # Alternate Text Rendering (wired up by fix_options_menu_extras in ois_patcher.py).
        (1,
         "    checkbox=24,127,96,12,SEND_ANALYTICS,`7Send Analytics,SUBMENU_OPTIONS\n"
         "    checkbox=24,141,96,12,KEY_SOUNDS,`7Keyboard Sounds,SUBMENU_OPTIONS\n"
         "    checkbox=24,155,96,12,NO_CAMERA_MOTION,`7Turn off camera motion,SUBMENU_OPTIONS\n"
         "    checkbox=24,169,96,12,USE_SCROLL_WHEEL,`7Use scroll wheel to zoom out of monitors,SUBMENU_OPTIONS\n"
         "    checkbox=24,183,96,12,TOOLTIPS,`7Show tooltips,SUBMENU_OPTIONS\n",
         "    checkbox=24,127,96,12,KEY_SOUNDS,`7Keyboard Sounds,SUBMENU_OPTIONS\n"
         "    checkbox=24,141,96,12,NO_CAMERA_MOTION,`7Turn off camera motion,SUBMENU_OPTIONS\n"
         "    checkbox=24,155,96,12,USE_SCROLL_WHEEL,`7Use scroll wheel to zoom out of monitors,SUBMENU_OPTIONS\n"
         "    checkbox=24,169,96,12,TOOLTIPS,`7Show tooltips,SUBMENU_OPTIONS\n"
         "    checkbox=188,127,112,12,SKIP_INTRO,`7Skip Intro,SUBMENU_OPTIONS\n"
         "    checkbox=188,141,112,12,ALWAYS_SHOW_MENU,`7Always Show Menu,SUBMENU_OPTIONS\n"
         "    checkbox=188,169,112,12,ALTERNATE_TEXT,`7Alt Text Rendering,SUBMENU_OPTIONS\n"
         "    text=24,185,40,12,`7Name:,NONE,SUBMENU_OPTIONS\n"
         "    textbox=64,183,96,MULTI_NAME,12,SUBMENU_OPTIONS\n"),
    ],


    # BUG-032: the Comms Download / Sync terminal is a square (192x192)
    # screen. The game only builds its log and "?" help pages for 4:3 and
    # 16:9 screens (the only help/log layouts that exist), so on a square
    # screen `hasmenu=true` can never produce working pages, and the
    # buttons are dead. The Ceres III version never set the flag; the
    # Enceladus and Proxima versions did. Cleared on those two so the
    # terminal is the same on all three ships.
    "enceladus_communications.txt": [
        (1,
         "    hasmenu=true\n\tscreen=e_commstate",
         "\tscreen=e_commstate"),
    ],
    "proxima_comms.txt": [
        (1,
         "    hasmenu=true\n\tscreen=c_commstate",
         "\tscreen=c_commstate"),
    ],

    # Aki Hasagawa's stealth tips (owi_akihasagawa3.txt) say to turn inside "blue nebulae only", but the nav screen
    # you start with cannot tell nebulae apart: the nav computers come in three skins (uiprefix NavMap1/2/3 in
    # modules_navcom.txt) and only NavMap3 draws the three nebula kinds in different colours.  NavMap2 (NM/60, the
    # Ceres MkIII's stock one, and SNM/50) draws all of them in the same blue, NavMap1 (NM/80, NM/99, SNM/40, SNM/66)
    # in the same green.  Two new elements (805, 806) in Aki's voice follow the "blue nebulae only" line.
    "owi_akihasagawa3.txt": [
        (1,
         "Only use those if you absolutely HAVE to.\ntaketo=810\nend conversationelement\n",
         "Only use those if you absolutely HAVE to.\ntaketo=805\nend conversationelement\n"
         "\n"
         "begin conversationelement\n"
         "elementid=805\n"
         "text=Oh #stand_chintouch wait, one catch with that, and it's a sneaky one. 'Blue nebulae' only helps if your nav screen "
         "can actually tell nebulae apart. The nav computer on a stock Ceres, the NM/60 (and the SNM/50 too), paints EVERY "
         "nebula the same blue, the nasty ones included. So a nebula that'll cook your systems looks exactly like a safe one. "
         "Not ideal, haha.\n"
         "taketo=806\n"
         "end conversationelement\n"
         "\n"
         "begin conversationelement\n"
         "elementid=806\n"
         "text=What you want is a full colour nav computer, the CNM and NV/T ones. On those the safe nebulae are a pale blue, "
         "the charged ones are purple, and the deadly ones are blotchy red and green. #stand_fingertip And if you went and bought "
         "one of the green screens instead, the NM/80, NM/99 or the SNM/40 and 66, well, that was a bit of a silly buy, "
         "because everything is green on those. Safe or deadly, doesn't matter!\n"
         "taketo=810\n"
         "end conversationelement\n"),
    ],

    # The follow-up email repeats the "blue nebula" tip; same caveat as above, as one more bullet.
    "owi_akihasagawaemail1.txt": [
        (1,
         "* Red and purple nebulae and asteroid belts are NOT your friends!^^",
         "* Red and purple nebulae and asteroid belts are NOT your friends!^^"
         "* Heads up: only a full colour nav computer (the CNM and NV/T ones) shows which nebulae are blue, purple or red. "
         "The NM/60 on a stock Ceres and the SNM/50 draw every nebula the same blue, and the green screens (NM/80, NM/99, "
         "SNM/40, SNM/66) draw them all green, so on those you can't tell a safe nebula from a deadly one.^^"),
    ],

    # Issue #71: power-supplying modules (batteries, solar wings, generators/reactors) should not roll
    # as "Low Power Use" in shops.
    "modules_batteries.txt": [
        (1, "#p.draw\nconfiguration=lowpoweruse,33,-1,-1,22,-1,-1,-1,52,-1,22,-1,-1,-1,52,-1,-1\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,33,-1,-1,22,-1,-1,-1,52,-1,22,-1,-1,-1,-1,22,-1\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,33,-1,-1,22,-1,-1,22,-1,-1,-1,-1,22,-1,-1,22,-1\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,-1,33,-1,52,-1,22,-1\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,-1,33,-1,52,-1,52,-1\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,-1,33,-1,52,-1,22,-1,33,-1\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,33,33,-1,52,-1,52,-1,22,22,-1,-1\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,33,33,-1,-1,-1,-1,-1,-1,-1,-1,-1,11,11,11,11\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,-1,-1,-1,-1,-1,-1,-1,-1,-1,11,11,11,11,43,43\n", ""),
    ],
    "modules_solar.txt": [
        (1, "#p.draw\nconfiguration=lowpoweruse,-1,52,22,52,22,22,22\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,-1,52,22,52,22,33,33\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,-1,52,22,52,22,33,-1\n", ""),
        (1, "#p.draw\nconfiguration=lowpoweruse,-1,52,52,-1,33,33,33\n", ""),
    ],
    "modules_generators.txt": [
        (1, "#POWER DRAW\nconfiguration=lowpoweruse,112,-1,33,33,33,43,-1,-1,-1,-1,-1,-1,-1,-1,-1\n", ""),
        (1, "#POWER DRAW\nconfiguration=lowpoweruse,112,33,33,43,-1,-1,-1,-1,-1,-1,-1,-1,-1,43,-1\n", ""),
        (1, "#POWER DRAW\nconfiguration=lowpoweruse,112,33,33,43,-1,-1,-1,-1,-1,-1,-1,-1,43,-1,-1\n", ""),
        (1, "#POWER DRAW\nconfiguration=lowpoweruse,112,33,-1,-1,22,52,-1,-1,43,-1,52,-1\n", ""),
        (1, "#POWER DRAW\nconfiguration=lowpoweruse,112,22,-1,-1,52,-1,-1,43,-1,52,22,-1\n", ""),
        (1, "#POWER DRAW\nconfiguration=lowpoweruse,112,22,-1,-1,52,-1,-1,52,22,-1,-1,22\n", ""),
        (1, "#POWER DRAW\nconfiguration=lowpoweruse,112,-1,33,-1,-1,43,-1,52,22,-1\n", ""),
        (1, "#POWER DRAW\nconfiguration=lowpoweruse,112,-1,33,-1,-1,52,22,-1,33,-1\n", ""),
        (1, "#POWER DRAW\nconfiguration=lowpoweruse,112,-1,-1,52,22,-1,33,-1,43,-1\n", ""),
        # Issue #77: mkiv defence slot[10] had 23 (clusterm) instead of 53 (tasconverter).
        (1, "configuration=defence,115,34,34,34,34,42,23,23,23,23,23,53,53,53,73\n",
            "configuration=defence,115,34,34,34,34,42,23,23,23,23,53,53,53,53,73\n"),
    ],

    # Issue #77: scm2 had roaut (30/33/34/35) in tasconverter slots [2] and [3] instead of 50/52/53/54.
    "modules_cms.txt": [
        (1,
         "configuration=new,60,60,30,30,20,20,-1,20,20\n"
         "#stealth\n"
         "configuration=stealth,60,60,35,-1,-1,24,-1,-1,24\n"
         "#PowerDraw\n"
         "configuration=lowpoweruse,61,61,33,-1,-1,22,-1,-1,22\n"
         "#Efficiency\n"
         "#configuration=boost,63,63,33,-1,-1,22,-1,-1,22\n"
         "#Sturdiness\n"
         "configuration=defence,60,60,34,34,23,23,73,23,23\n",
         "configuration=new,60,60,50,50,20,20,-1,20,20\n"
         "#stealth\n"
         "configuration=stealth,60,60,54,-1,-1,24,-1,-1,24\n"
         "#PowerDraw\n"
         "configuration=lowpoweruse,61,61,52,-1,-1,22,-1,-1,22\n"
         "#Efficiency\n"
         "#configuration=boost,63,63,33,-1,-1,22,-1,-1,22\n"
         "#Sturdiness\n"
         "configuration=defence,60,60,53,53,23,23,73,23,23\n"),
    ],

    # Issue #72: boost configs should use AK-XTA-40 (63, +18% eff) in populated microcomp slots.
    # NavComs had 60/61/62 (and nvt1 had 61, 62 instead of 63, 63).
    "modules_navcom.txt": [
        (1, "configuration=boost,60,50,20,30,-1,40,-1,-1\n",
            "configuration=boost,63,50,20,30,-1,40,-1,-1\n"),
        (1, "configuration=boost,61,33,33,43,43,-1\n",
            "configuration=boost,63,33,33,43,43,-1\n"),
        (1, "configuration=boost,61,33,33,43,43,-1,52,52,22,22\n",
            "configuration=boost,63,33,33,43,43,-1,52,52,22,22\n"),
        (1, "configuration=boost,61,33,33,-1,52,52,22,22\n",
            "configuration=boost,63,33,33,-1,52,52,22,22\n"),
        (1, "configuration=boost,61,33,33,-1,52,52,22,22,33\n",
            "configuration=boost,63,33,33,-1,52,52,22,22,33\n"),
        (1, "configuration=boost,61,33,33,-1,52,52,22,22,52,22\n",
            "configuration=boost,63,33,33,-1,52,52,22,22,52,22\n"),
        (2, "configuration=boost,61,33,33,-1,52,22,52,22,43\n",
            "configuration=boost,63,33,33,-1,52,22,52,22,43\n"),
        (1, "configuration=boost,61,33,33,-1,52,22,52,22,52,52,22,52\n",
            "configuration=boost,63,33,33,-1,52,22,52,22,52,52,22,52\n"),
        (1, "configuration=boost,61,33,33,-1,22,52,22,52,52,22,52,22,62,43,43\n",
            "configuration=boost,63,33,33,-1,22,52,22,52,52,22,52,22,63,43,43\n"),
        (1, "configuration=boost,61,33,33,-1,22,52,22,52,52,22,52,22,61\n",
            "configuration=boost,63,33,33,-1,22,52,22,52,52,22,52,22,63\n"),
        (1, "configuration=boost,61,33,33,-1,22,52,52,22,61,43,43,13,13\n",
            "configuration=boost,63,33,33,-1,22,52,52,22,63,43,43,13,13\n"),
    ],

    # Issue #77: Kruger KIJD-10's boost and defence configs were left sparse (-1 in 6 of 9 populated slots),
    # unlike every other jump drive's defence config, and boost was missing its hapnodes and tasconverters.
    "modules_jumpdrive.txt": [
        (1, "configuration=boost,91,-1,13,-1,-1,-1,52,-1,-1,-1\n",
            "configuration=boost,91,13,13,13,13,52,52,52,52,-1\n"),
        (1, "configuration=defence,92,-1,14,-1,-1,-1,53,-1,-1,-1\n",
            "configuration=defence,92,14,14,14,14,53,53,53,53,73\n"),
    ],

    # Issue #49: Two Sisters at (+320, +100) sits right on the top-left corner of the cluster map's
    # "Cur. Sect:" box, cutting off the end of its label. Moving it up to +130 clears the box while
    # staying well below UMS-451 (+195).
    "galaxy.txt": [
        (1, "    locationx=+320\n    locationy=+100\n",
            "    locationx=+320\n    locationy=+130\n"),
    ],

    # PDL 101 has 10 componentslot= entries in compinterfaces.txt, but all 5 of its configuration=
    # lines in modules_pds.txt had 12 entries (copied from/shared with pdl111, which has 12 slots).
    # Trim the 2 extra trailing clusterm entries from pdl101 only.
    "modules_pds.txt": [
        (1,
         "boottime=4\n\n\n\n"
         "basevalue=4235\n"
         "#ORIGINAL\n"
         "configuration=new,60,-1,20,50,50,20,50,50,20,20,20,20\n"
         "#stealth\n"
         "configuration=stealth,60,-1,24,54,-1,-1,-1,54,-1,24,-1,24\n"
         "#PowerDraw\n"
         "configuration=lowpoweruse,61,-1,22,52,-1,-1,-1,52,-1,22,-1,22\n"
         "#Efficiency\n"
         "configuration=boost,63,-1,22,52,-1,-1,-1,52,-1,22,-1,22\n"
         "#Sturdiness\n"
         "configuration=defence,60,73,23,53,53,23,53,53,23,23,23,23\n",
         "boottime=4\n\n\n\n"
         "basevalue=4235\n"
         "#ORIGINAL\n"
         "configuration=new,60,-1,20,50,50,20,50,50,20,20\n"
         "#stealth\n"
         "configuration=stealth,60,-1,24,54,-1,-1,-1,54,-1,24\n"
         "#PowerDraw\n"
         "configuration=lowpoweruse,61,-1,22,52,-1,-1,-1,52,-1,22\n"
         "#Efficiency\n"
         "configuration=boost,63,-1,22,52,-1,-1,-1,52,-1,22\n"
         "#Sturdiness\n"
         "configuration=defence,60,73,23,53,53,23,53,53,23,23\n"),
    ],

    # Capability Milton / Naivid Aziz (Steam discussion reports):
    # Component id=94 does not exist in components.txt (only 92=Ventarii V/MN-1 and
    # 93=Elander EMN-5 exist).  Buying the dodgy Mag Node from Naivid Aziz crashed the
    # game because of addcomponent=94.  Point all 94 checks/adds/removes to 92.
    "cpb_naividaziz.txt": [
        (2, "addcomponent=94", "addcomponent=92"),
    ],
    "cpb_capabilitymilton2.txt": [
        (4, "hascomponent=94", "hascomponent=92"),
        (3, "hascomponent!=94", "hascomponent!=92"),
        (2, "removecomponent=94", "removecomponent=92"),
    ],
    "cpb_capabilitymilton3.txt": [
        (4, "hascomponent=94", "hascomponent=92"),
        (3, "hascomponent!=94", "hascomponent!=92"),
        (2, "removecomponent=94", "removecomponent=92"),
    ],
    # Duplicate timeout email + missing guard so turning in the Mag Node suppresses
    # the "I'm not angry I'm just disappointed" email.
    "cpb_capabilitymiltonemail1.txt": [
        (1, "begin email\nfrom=Capability Milton\nsubject=Elander Mag Node\n"
            "body=Hi Captain,^^If you're still looking for that Elander Mag Node, don't worry about it. The Regalia couldn't leave port so as it turns out that diplomatic mission is gonna be handled using public ferries.^^I'm not angry I'm just disappointed, it's not you it's me and all that jazz...^^CM\n"
            "req=cpb_capabilitymiltontimeup\nreq=cpb_capabilitymiltonconv2\nend email\n\n"
            "begin email\nfrom=Capability Milton\nsubject=Elander Mag Node\n"
            "body=Hi Captain,^^If you're still looking for that Elander Mag Node, don't worry about it. The Regalia couldn't leave port so as it turns out that diplomatic mission is gonna be handled using public ferries.^^I'm not angry I'm just disappointed, it's not you it's me and all that jazz...^^CM\n"
            "req=cpb_capabilitymiltontimeup\nreq=cpb_capabilitymiltonconv2\nend email",
            "begin email\nfrom=Capability Milton\nsubject=Elander Mag Node\n"
            "body=Hi Captain,^^If you're still looking for that Elander Mag Node, don't worry about it. The Regalia couldn't leave port so as it turns out that diplomatic mission is gonna be handled using public ferries.^^I'm not angry I'm just disappointed, it's not you it's me and all that jazz...^^CM\n"
            "req=cpb_capabilitymiltontimeup\nreq=cpb_capabilitymiltonconv2\nreq=!cpb_capabilitymiltonemail3\nend email"),
    ],
    # Heather Price: declining via email should suppress the "didn't show up" timeout email.
    "svo_heatherpriceemail1.txt": [
        (1, "req=svo_heathertimeout\nreq=!svo_heatherpriceconv1done\nend email",
            "req=svo_heathertimeout\nreq=!svo_heatherpriceconv1done\nreq=!svo_declinedheather\nend email"),
    ],
    # Yasmin Cheng: don't send the "disabled & spotted" failure email if VH-784 was
    # destroyed undetected.
    "smj_yasminchengemail2.txt": [
        (1, "req=has_disabled_vh-784\nreq=!smj_detected\nend email",
            "req=has_disabled_vh-784\nreq=!has_destroyed_vh-784\nreq=!smj_detected\nend email"),
    ],
    # Amos Klein / Rachelle Chevaillier: clear "Take Metals to Capricorn Industrial"
    # after delivering to Rachelle, and fix misspelled Pyramid Logistics license ID.
    "scc_notes.txt": [
        (1, "req=scc_unknownshipconv1\nreq=!scc_deliverytimeout\nreq=!scc_readmariskahowarthemail1\nend storynote",
            "req=scc_unknownshipconv1\nreq=!scc_deliverytimeout\nreq=!scc_readmariskahowarthemail1\nreq=!scc_rachellechevailierconv1done\nend storynote"),
    ],
    "scc_rachellechevailier.txt": [
        (1, "givelicense=pryamid", "givelicense=pyramidlogistics"),
    ],
    # Hillary Temkin / SS Platypus: jumping directly from Sagan's Lights to Leo skips
    # Tega (sector 3), so dup_ulencefederationconv1 never runs and dup_shipdespawn is
    # never set -- causing Bram Harper to spawn and attack you later in Tega even after
    # the mission is finished. Guard the ship, hail timedflag, and hail conversation on
    # both paramedic endings, and also set dup_shipdespawn when either ending completes.
    "dup_ships.txt": [
        (1, "req=dup_shipspawn\n",
            "req=dup_shipspawn\nreq=!dup_shipdespawn\nreq=!dup_paramedicconv1done\nreq=!dup_paramedicconv2done\n"),
    ],
    "dup_timedflags.txt": [
        (1, "req=dup_ulencefederationconv1ready\nreq=in_sector_3\nflag=dup_ulencefederationconv1\ndelay=.1\nend timedflag",
            "req=dup_ulencefederationconv1ready\nreq=in_sector_3\nreq=!dup_paramedicconv1done\nreq=!dup_paramedicconv2done\nflag=dup_ulencefederationconv1\ndelay=.1\nend timedflag"),
        (1, "req=dup_ulencefederationconv1done\nreq=!in_sector_3\nflag=dup_shipdespawn\nend timedflag",
            "req=dup_ulencefederationconv1done\nreq=!in_sector_3\nflag=dup_shipdespawn\nend timedflag\n\n"
            "begin timedflag\nreq=dup_paramedicconv1done\nflag=dup_shipdespawn\nend timedflag\n\n"
            "begin timedflag\nreq=dup_paramedicconv2done\nflag=dup_shipdespawn\nend timedflag"),
    ],
    "dup_ulencefederation.txt": [
        (1, "    req=dup_ulencefederationconv1\n    req=!dup_ulencefederationconv1done\n",
            "    req=dup_ulencefederationconv1\n    req=!dup_ulencefederationconv1done\n    req=!dup_paramedicconv1done\n    req=!dup_paramedicconv2done\n"),
    ],
    # Queen Anne's Revenge: don't respawn in Cansa after being destroyed.
    "wsc_ships.txt": [
        (1, "req=!wsc_timeup\n", "req=!wsc_timeup\n    req=!has_destroyed_xc-772\n"),
    ],
    # Entering the Engine Room on ships with full filename values in engineeringunderlay=
    # caused ois.exe to load "EngineOverlay_<value>.png" (e.g.
    # EngineOverlay_EngineOverlay_Ceres.png.png) and crash. Use bare ship names matching
    # playableships.txt.
    "otherships.txt": [
        (1, "engineeringunderlay=EngineOverlay_Ceres.png", "engineeringunderlay=Ceres"),
    ],
    "ventarii.txt": [
        (1, "engineeringunderlay=EngineOverlay_Ceres.png", "engineeringunderlay=Ceres"),
        (1, "engineeringunderlay=EngineOverlay_Proxima.png", "engineeringunderlay=Proxima"),
        (1, "engineeringunderlay=EngineOverlay_Enceladus.png", "engineeringunderlay=Enceladus"),
        (3, "engineeringunderlay=Ceres_EngineOverlay.png", "engineeringunderlay=Ceres"),
    ],
    "arakaki.txt": [
        (1, "engineeringunderlay=Ceres_EngineOverlay.png", "engineeringunderlay=Ceres"),
    ],
    "harriswilson.txt": [
        (2, "engineeringunderlay=Ceres_EngineOverlay.png", "engineeringunderlay=Ceres"),
    ],
}


# Spelling and grammar fixes, generated by tools/textcheck/ois_textcheck.py into
# text_fixes.py (same shape as FIXES: file -> [(count, old snippet, new snippet)]).
# Merged per file because a file can appear in both tables; the entries here run
# after the ones above. If text_fixes.py is absent a warning is printed and only FIXES is applied.
try:
    from text_fixes import TEXT_FIXES
except ImportError:
    print("[WARN] text_fixes.py not found next to apply_data_fixes.py -- the spelling and "
          "grammar corrections will NOT be installed. Keep the patcher's files together.")
    TEXT_FIXES = {}
for _name, _entries in TEXT_FIXES.items():
    FIXES.setdefault(_name, []).extend(_entries)

# --- PLUGIN HOOK ---
try:
    from personal_variants import DATA_FIXES  # pyright: ignore[reportMissingImports]
    for _name, _entries in DATA_FIXES.items():
        FIXES.setdefault(_name, []).extend(_entries)
except ImportError:
    pass
# -------------------



# Module purchase emails (see ois_patcher.fix_module_purchase_email). Most categories
# share one email text across every model ("Thank you for purchasing this weapons
# module!"), so it never says which model or maker it is about. The grapple arms
# and batteries already open with "...your <maker> <model> <type>"; this gives the
# shared ones the same opening, built at install time from the player's own
# modules_*.txt (nothing from the game is bundled). Only the first sentence changes.
import re

_GENERIC_EMAIL_OPENING = re.compile(
    r"^(Thank you for purchasing|Congratulations on purchasing) this ([^!.^]+?)([!.])")


# Depots.  The game has a complete "DP-9 Depot" station class (spacestationclasses.txt, type=depot) with
# hull repair (5 credits per repair point), module repair, countermeasure refill and a torpedo rearm, plus the
# docking-screen buttons for them -- but no sector file ever places one, so none can be found.  This adds one
# `begin depot` block to each of the main systems, 25 Gm from that system's first listed station (the other
# side if that would leave the map).  File -> name shown on the nav screen.
DEPOT_SECTORS = (
    ("sector_cansa.txt", "Cansa"), ("sector_carruthers.txt", "Carruthers"), ("sector_diwali.txt", "Diwali"),
    ("sector_galileo.txt", "Galileo"), ("sector_leo.txt", "Leo"), ("sector_magella.txt", "Magella"),
    ("sector_maru.txt", "Maru"), ("sector_parssus.txt", "Parssus"), ("sector_sagan.txt", "Sagan"),
    ("sector_tega.txt", "Tega"), ("sector_twosisters.txt", "Two Sisters"),
)
DEPOT_OFFSET = 25
DEPOT_MAP_LIMIT = 330


def depot_block(index, name, x, y):
    return ("\nbegin depot\n\tname=%s Depot\n\trego=OP-DEPOT%02d\n\tclass=dp9\n\tlocationx=%d\n\tlocationy=%d\n"
            "end depot\n" % (name, index, x, y))


def add_depot(text, index, name):
    """Returns `text` with a depot after the first station block, or None if it has no usable station."""
    import re
    m = re.search(r"begin station\r?\n(.*?)end station\r?\n", text, re.S)
    if not m or "begin depot" in text:
        return None
    lx = re.search(r"^\s*locationx=(-?\d+)", m.group(1), re.M)
    ly = re.search(r"^\s*locationy=(-?\d+)", m.group(1), re.M)
    if not (lx and ly):
        return None
    x, y = int(lx.group(1)), int(ly.group(1))
    x += DEPOT_OFFSET if abs(x + DEPOT_OFFSET) <= DEPOT_MAP_LIMIT else -DEPOT_OFFSET
    return text[:m.end()] + depot_block(index, name, x, y) + text[m.end():]


def fix_asteroid_navpoints(assets_dir, mod_dst_dir, radius=30):
    """Promote normal/stealth/warning navpoints inside asteroid fields to meshtype=hazard
    so Pather applies the 50.0 hazard cost instead of 1.0-3.0.
    Returns (navpoints_updated, sectors_updated)."""
    assets_dir, mod_dst_dir = Path(assets_dir), Path(mod_dst_dir)
    r2 = radius * radius
    nav_count = sec_count = 0
    for src in sorted(assets_dir.glob("sector_*.txt")):
        dst = mod_dst_dir / src.name
        text = (dst if dst.is_file() else src).read_text(encoding="utf-8")
        asts = []
        for blk in re.findall(r"begin asteroidfield\s*(.*?)end asteroidfield", text, re.S):
            lx = re.search(r"^\s*locationx=(-?\d+)", blk, re.M)
            ly = re.search(r"^\s*locationy=(-?\d+)", blk, re.M)
            if lx and ly:
                asts.append((int(lx.group(1)), int(ly.group(1))))
        if not asts:
            continue
        changed_here = 0

        def _fix_nav(m):
            nonlocal changed_here
            blk = m.group(0)
            mt = re.search(r"(?m)^(\s*meshtype=)(normal|stealth|warning)(\s*)$", blk)
            if not mt:
                return blk
            lx = re.search(r"^\s*locationx=(-?\d+)", blk, re.M)
            ly = re.search(r"^\s*locationy=(-?\d+)", blk, re.M)
            if not (lx and ly):
                return blk
            nx, ny = int(lx.group(1)), int(ly.group(1))
            if any((nx - ax) ** 2 + (ny - ay) ** 2 <= r2 for ax, ay in asts):
                changed_here += 1
                return blk[:mt.start(2)] + "hazard" + blk[mt.end(2):]
            return blk

        new_text = re.sub(r"begin navpoint\r?\n.*?end navpoint", _fix_nav, text, flags=re.S)
        if changed_here:
            mod_dst_dir.mkdir(parents=True, exist_ok=True)
            dst.write_text(new_text, encoding="utf-8")
            nav_count += changed_here
            sec_count += 1
    return nav_count, sec_count


def apply_depots(assets_dir, mod_dst_dir):
    """Writes the depot-carrying sector files into the mod folder.  Returns how many were written."""
    assets_dir, mod_dst_dir = Path(assets_dir), Path(mod_dst_dir)
    done = 0
    for index, (filename, name) in enumerate(DEPOT_SECTORS):
        src = mod_dst_dir / filename
        if not src.is_file():
            src = assets_dir / filename
        if not src.is_file():
            print(f"  [SKIP] {filename}: not found in {assets_dir}")
            continue
        out = add_depot(src.read_text(encoding="utf-8"), index, name)
        if out is None:
            print(f"  [SKIP] {filename}: no station block to place a depot next to, or already has a depot")
            continue
        (mod_dst_dir / filename).write_text(out, encoding="utf-8")
        done += 1
    return done


_MISSING_EMAIL_TEMPLATES = {
    "battery": "Thank you for purchasing your {maker} {name} battery module!^^Check your bridge power bars to monitor stored capacity and net power flow, and keep spare batteries healthy so your ship stays powered under heavy load.",
    "generator": "Thank you for purchasing your {maker} {name} reactor module!^^Remember to monitor your reactor's emissions on the power screen, as higher output increases your thermal and EM signature.",
    "helm": "Thank you for purchasing your {maker} {name} helm control module!^^Your helm links ship orientation, main drive control, and console tabs together—keep its components repaired so your bridge displays stay online.",
    "ladar": "Thank you for purchasing your {maker} {name} LADAR module!^^LADAR provides active short-range scanning from your sensor console when you need detailed contact data.",
    "maindrive": "Thank you for purchasing your {maker} {name} main drive module!^^Adjust your drive power level on the helm screen to balance acceleration against power draw and emissions.",
    "nav": "Thank you for purchasing your {maker} {name} navigation computer!^^Use your nav screen to plot waypoints, check nebula hazards, and plan sector jumps.",
    "rcs": "Thank you for purchasing your {maker} {name} RCS thruster module!^^Your reaction control system handles ship rotation—higher thrust turns faster, though firing RCS increases your emissions.",
    "sensor": "Thank you for purchasing your {maker} {name} sensor suite!^^Monitor your passive sensors to detect and classify contacts before they spot you.",
}


def add_missing_module_emails(assets_dir, mod_dst_dir):
    """Adds email= lines to purchasable modules that shipped without one (Issue #75)."""
    assets_dir, mod_dst_dir = Path(assets_dir), Path(mod_dst_dir)
    added = 0
    for src in sorted(assets_dir.glob("modules_*.txt")):
        if src.name == "modules_npc.txt":
            continue
        dst = mod_dst_dir / src.name
        text = (dst if dst.is_file() else src).read_text(encoding="utf-8")
        new_blocks, n = [], 0
        for block in re.split(r"(?m)^(?=begin module\s*$)", text):
            bv = re.search(r"(?m)^\s*basevalue=(\d+)\s*$", block)
            mtype = re.search(r"(?m)^\s*type=(\S+)\s*$", block)
            name = re.search(r"(?m)^\s*name=(.+?)\s*$", block)
            maker = re.search(r"(?m)^\s*manufacturer=(.+?)\s*$", block)
            has_email = re.search(r"(?m)^\s*email=", block) is not None
            if (not has_email and bv and int(bv.group(1)) > 0 and mtype and name and maker
                    and mtype.group(1) in _MISSING_EMAIL_TEMPLATES):
                body = _MISSING_EMAIL_TEMPLATES[mtype.group(1)].format(
                    maker=maker.group(1), name=name.group(1)
                )
                replaced, count = re.subn(r"(?m)^(?=end module\b)", f"email={body}\n", block, count=1)
                if count:
                    block = replaced
                    n += 1
            new_blocks.append(block)
        if n:
            mod_dst_dir.mkdir(parents=True, exist_ok=True)
            dst.write_text("".join(new_blocks), encoding="utf-8")
            added += n
    return added


def personalise_module_emails(assets_dir, mod_dst_dir):
    """Returns the number of module emails rewritten."""
    assets_dir, mod_dst_dir = Path(assets_dir), Path(mod_dst_dir)
    changed = 0
    for src in sorted(assets_dir.glob("modules_*.txt")):
        dst = mod_dst_dir / src.name
        text = (dst if dst.is_file() else src).read_text(encoding="utf-8")
        new_text, n = [], 0
        for block in re.split(r"(?m)^(?=begin module\s*$)", text):
            name = re.search(r"(?m)^\s*name=(.+?)\s*$", block)
            maker = re.search(r"(?m)^\s*manufacturer=(.+?)\s*$", block)
            if name is not None and maker is not None:
                maker_name = maker.group(1)
                module_name = name.group(1)

                def fix(m):
                    nonlocal n
                    body = m.group(2)
                    mm = _GENERIC_EMAIL_OPENING.match(body)
                    if not mm:
                        return m.group(0)
                    n += 1
                    return (m.group(1) + mm.group(1) + " your " + maker_name + " "
                            + module_name + " " + mm.group(2) + mm.group(3) + body[mm.end():])
                block = re.sub(r"(?m)^(\s*email=)(.*)$", fix, block, count=1)
            new_text.append(block)
        if n:
            mod_dst_dir.mkdir(parents=True, exist_ok=True)
            dst.write_text("".join(new_text), encoding="utf-8")
            changed += n
    return changed


# The game only reads news_*.txt and info_*.txt straight from its own assets/
# folder (GameLogic loads them via OSInterface::listFiles(".\\assets\\*"), which never
# looks at mod folders), so the mod system cannot override them.  Those fixes are
# therefore applied to the files in place, with the untouched originals kept in a
# folder OUTSIDE assets/ -- a backup left inside assets/ would itself match the
# "news_" prefix and be loaded as a second article.
INPLACE_PREFIXES = ("news_", "info_")
ORIGINALS_DIRNAME = "oisbugfix_original_assets"


def is_inplace(filename):
    return filename.startswith(INPLACE_PREFIXES)


def _apply_line_fixes(content, line_fixes):
    """Returns the fixed text, or None if any snippet does not match exactly."""
    for expected_count, old_line, new_line in line_fixes:
        if content.count(old_line) != expected_count:
            return None
        content = content.replace(old_line, new_line)
    return content


def apply_inplace(assets_dir, backup_dir):
    """Applies the news_/info_ fixes directly to assets/, keeping originals.

    Safe to re-run: the backup (if present) is the pristine source, unless the
    game files changed underneath it (a game update), in which case the current
    files become the new originals.  Returns (applied, skipped)."""
    assets_dir, backup_dir = Path(assets_dir), Path(backup_dir)
    applied = skipped = 0
    for filename, line_fixes in FIXES.items():
        if not is_inplace(filename):
            continue
        target = assets_dir / filename
        if not target.is_file():
            print(f"  [SKIP] {filename}: not found in {assets_dir}")
            skipped += 1
            continue
        backup = backup_dir / filename
        current = target.read_bytes().decode("utf-8")
        original = current
        if backup.is_file():
            saved = backup.read_bytes().decode("utf-8")
            if current == saved or current == _apply_line_fixes(saved, line_fixes):
                original = saved
            # else: the game file changed since we backed it up -> treat it as the new original
        fixed = _apply_line_fixes(original, line_fixes)
        if fixed is None:
            print(f"  [SKIP] {filename}: expected known text, found something different -- "
                  f"different game version or already modified")
            skipped += 1
            continue
        backup_dir.mkdir(parents=True, exist_ok=True)
        if not backup.is_file() or backup.read_bytes().decode("utf-8") != original:
            backup.write_bytes(original.encode("utf-8"))
        target.write_bytes(fixed.encode("utf-8"))
        applied += 1
    if applied:
        print(f"  [OK] {applied} news/info article(s) corrected in place "
              f"(originals kept in {backup_dir.name}/)")
    return applied, skipped


def apply_all(assets_dir, mod_dst_dir):
    """Reads each affected file from `assets_dir` (the user's own game
    install), applies the verified line fixes, and writes the result into
    `mod_dst_dir`. Returns (applied_count, skipped_count)."""
    assets_dir = Path(assets_dir)
    mod_dst_dir = Path(mod_dst_dir)
    mod_dst_dir.mkdir(parents=True, exist_ok=True)

    applied, skipped = 0, 0
    for filename, line_fixes in FIXES.items():
        if is_inplace(filename):
            continue          # handled by apply_inplace(); the mod system cannot override these
        src = assets_dir / filename
        if not src.is_file():
            print(f"  [SKIP] {filename}: not found in {assets_dir}")
            skipped += 1
            continue

        content = src.read_text(encoding="utf-8")
        ok = True
        for expected_count, old_line, new_line in line_fixes:
            actual_count = content.count(old_line)
            if actual_count != expected_count:
                print(f"  [SKIP] {filename}: expected {expected_count} occurrence(s) of a known line, "
                      f"found {actual_count} -- different game version or already modified")
                ok = False
                break
            content = content.replace(old_line, new_line)

        if not ok:
            skipped += 1
            continue

        (mod_dst_dir / filename).write_text(content, encoding="utf-8")
        applied += 1
        print(f"  [OK] {filename}")

    depots = apply_depots(assets_dir, mod_dst_dir)
    if depots:
        print(f"  [OK] {depots} depots added (repair, rearm and countermeasure refill)")

    ast_navs, ast_secs = fix_asteroid_navpoints(assets_dir, mod_dst_dir)
    if ast_navs:
        print(f"  [OK] {ast_navs} navpoint(s) inside asteroid fields marked as meshtype=hazard across {ast_secs} sector(s)")

    added_emails = add_missing_module_emails(assets_dir, mod_dst_dir)
    if added_emails:
        print(f"  [OK] {added_emails} module purchase emails added for modules without one")

    emails = personalise_module_emails(assets_dir, mod_dst_dir)
    if emails:
        print(f"  [OK] {emails} module purchase emails now name their own model and maker")

    return applied, skipped


def install(game_root, bundled_mod_dir):
    """Full mod install: copies this project's own modinfo.txt as-is
    (it's original content, not derived from the game), then generates
    every data fix from the user's own assets/ folder. `game_root` is the
    folder containing ois.exe; `bundled_mod_dir` is this script's own
    mod/oisbugfix folder (just modinfo.txt)."""
    game_root = Path(game_root)
    assets_dir = game_root / "assets"
    mods_dir = game_root / "ObjectsInSpace" / "mods"
    mod_dst = mods_dir / "oisbugfix"

    if not assets_dir.is_dir():
        print(f"[SKIP] Bugfix mod: expected assets folder not found at {assets_dir} -- "
              f"is this really the game's install folder? Skipping mod install.")
        return False

    if mod_dst.exists():
        shutil.rmtree(mod_dst)
    mods_dir.mkdir(parents=True, exist_ok=True)

    modinfo_src = Path(bundled_mod_dir) / "modinfo.txt"
    if not modinfo_src.is_file():
        print(f"[SKIP] Bugfix mod: modinfo.txt not found at {modinfo_src}")
        return False
    mod_dst.mkdir(parents=True)
    shutil.copy2(modinfo_src, mod_dst / "modinfo.txt")

    applied, skipped = apply_all(assets_dir, mod_dst)
    a2, s2 = apply_inplace(assets_dir, game_root / ORIGINALS_DIRNAME)
    applied, skipped = applied + a2, skipped + s2

    print(f"\n[OK] Bugfix mod: {applied} fix(es) applied, {skipped} skipped -- installed to {mod_dst}")
    return True
