import streamlit as st
import xml.etree.ElementTree as ET
from io import BytesIO
import zipfile
import re

st.set_page_config(page_title="Sportscode to OpenField Converter")

VALID_CODES = {
    "Start",
    "Ball Out",
    "Contested Possession",

    "LCFC Possession",
    "Opp Possession",

    "LCFC Final Third Entry",
    "LCFC Final Third Entry Left",
    "LCFC Final Third Entry Right",
    "LCFC Final Third Entry Central",

    "Opp Final Third Entry",
    "Opp Final Third Entry Left",
    "Opp Final Third Entry Right",
    "Opp Final Third Entry Central",

    "LCFC Pocket Pass",
    "LCFC Pocket Pass Successful",
    "LCFC Pocket Pass Unsuccessful",

    "LCFC In Behind Pass",
    "LCFC In Behind Pass Successful",
    "LCFC In Behind Pass Unsuccessful",

    "LCFC Penalty Box Entry",
    "LCFC Penalty Box Entry Successful",
    "LCFC Penalty Box Entry Unsuccessful",

    "Opp Penalty Box Entry",
    "Opp Penalty Box Entry Successful",
    "Opp Penalty Box Entry Unsuccessful",

    "LCFC Cut Back",
    "LCFC Cut Back Successful",
    "LCFC Cut Back Unsuccessful",

    "Opp Cut Back",
    "Opp Cut Back Successful",
    "Opp Cut Back Unsuccessful",

    "LCFC Shot",
    "LCFC Shot On Target",
    "LCFC Shot Off and Blocked",

    "Opp Shot",
    "Opp Shot On Target",
    "Opp Shot Off and Blocked",

    "LCFC Wide and Deep Cross",
    "LCFC Wide and Deep Cross Successful",
    "LCFC Wide and Deep Cross Unsuccessful",

    "Opp Wide and Deep Cross",
    "Opp Wide and Deep Cross Successful",
    "Opp Wide and Deep Cross Unsuccessful",

    "LCFC Opposition Half Regain",
    "LCFC High Press Shot",

    "Opp Transition Shot",
    "Opp Big Chance",

    "LCFC Goal",
    "Opp Goal",
}

RENAME_RULES = {

    "Kick-off": "Start",

    "LCFC Shot Off/Blocked":
        "LCFC Shot Off and Blocked",

    "Opp Shot Off/Blocked":
        "Opp Shot Off and Blocked",

    "LCFC Wide/Deep Cross":
        "LCFC Wide and Deep Cross",

    "LCFC Wide/Deep Cross Successful":
        "LCFC Wide and Deep Cross Successful",

    "LCFC Wide/Deep Cross Unsuccessful":
        "LCFC Wide and Deep Cross Unsuccessful",

    "Opp Wide/Deep Cross":
        "Opp Wide and Deep Cross",

    "Opp Wide/Deep Cross Successful":
        "Opp Wide and Deep Cross Successful",

    "Opp Wide/Deep Cross Unsuccessful":
        "Opp Wide and Deep Cross Unsuccessful",

    "Left Half-space":
        "Left Half space",

    "Right Half-space":
        "Right Half space",
}

REMOVE_CONTAINS = [
    "Coach Review",
    "Post-match",
    "HT (Analyst)",
    "HT (Bench)",
    "Half Time Organiser",
]

REMOVE_EXACT = {
    "LCFC Throw-in",
    "LCFC Corner",
    "LCFC Goal-kick",
    "LCFC Free-kick",

    "Opp Throw-in",
    "Opp Corner",
    "Opp Goal-kick",
    "Opp Free-kick",

    "Offside",
}

st.title("Sportscode → OpenField XML Converter")

uploaded_file = st.file_uploader(
    "Upload Sportscode XML",
    type=["xml"]
)

def is_player_row(code):
    return bool(re.match(r"^\d+\.\s", code))

def build_xml(events):

    root = ET.Element("file")

    all_instances = ET.SubElement(
        root,
        "ALL_INSTANCES"
    )

    for idx, event in enumerate(events, start=1):

        inst = ET.SubElement(
            all_instances,
            "instance"
        )

        ET.SubElement(inst, "ID").text = str(idx)
        ET.SubElement(inst, "start").text = str(event["start"])
        ET.SubElement(inst, "end").text = str(event["end"])
        ET.SubElement(inst, "code").text = event["code"]

    return ET.tostring(
        root,
        encoding="utf-8",
        xml_declaration=True
    )

if uploaded_file:

    try:
        text = uploaded_file.read().decode("utf-16")
    except:
        uploaded_file.seek(0)
        text = uploaded_file.read().decode(
            errors="ignore"
        )

    root = ET.fromstring(text)

    all_instances = root.find(
        "ALL_INSTANCES"
    )

    events = []
    kickoffs = []

    for inst in all_instances.findall("instance"):

        code = inst.findtext(
            "code",
            ""
        ).strip()

        start = float(
            inst.findtext("start", "0")
        )

        end = float(
            inst.findtext("end", "0")
        )

        if code == "Kick-off":
            kickoffs.append(start)

        if is_player_row(code):
            continue

        if code in REMOVE_EXACT:
            continue

        remove = False

        for item in REMOVE_CONTAINS:
            if item in code:
                remove = True

        if remove:
            continue

        code = RENAME_RULES.get(code, code)

        if code not in VALID_CODES and code != "Start":
            continue

        events.append({
            "start": start,
            "end": end,
            "code": code
        })

    kickoffs = sorted(kickoffs)

    if len(kickoffs) < 2:
        st.error(
            "Could not find second Kick-off."
        )
        st.stop()

    split_point = kickoffs[1]

    first_half = []
    second_half = []

    first_start_created = False
    second_start_created = False

    for event in events:

        if event["start"] < split_point:

            if event["code"] == "Start":

                if first_start_created:
                    continue

                first_start_created = True

            first_half.append(event)

        else:

            if event["code"] == "Start":

                if second_start_created:
                    continue

                second_start_created = True

            second_half.append(event)

    xml_first = build_xml(first_half)
    xml_second = build_xml(second_half)

    zip_buffer = BytesIO()

    with zipfile.ZipFile(
        zip_buffer,
        "w",
        zipfile.ZIP_DEFLATED
    ) as zip_file:

        zip_file.writestr(
            "OpenField_1st_half.xml",
            xml_first
        )

        zip_file.writestr(
            "OpenField_2nd_half.xml",
            xml_second
        )

    st.success("Conversion complete")

    st.write(
        f"First-half events: {len(first_half)}"
    )

    st.write(
        f"Second-half events: {len(second_half)}"
    )

    st.download_button(
        "Download XML files",
        data=zip_buffer.getvalue(),
        file_name="OpenField_XMLs.zip",
        mime="application/zip",
    )
