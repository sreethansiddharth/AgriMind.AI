"""Starter entries for the Help & Experts directory.

Only well-known public institutions and national schemes, with their name, type, town/district, approximate location and official website.
No phone numbers, e-mails or street addresses are invented. The phone numbers and e-mails in PHONES / EMAILS below were copied exactly from
each institution's own official website (the page is noted next to each one, checked 29 Nov 2026); anything not printed there is left empty.
A directory admin should still confirm them and mark the record "verified". Every entry is shown to farmers as "not yet verified" with its source, and coordinates are approximate
(town centre) and only used for "nearest first" sorting.
"""
NATIONAL = "All India"
SRC = "Institution's official website (public listing; not yet verified by AgriMind)"

# name, type, state, district, lat, lon, website, expertise, parent organisation
CENTRES = [
    ("Professor Jayashankar Telangana State Agricultural University (PJTSAU)", "agri_university", "Telangana", "Hyderabad", 17.322, 78.402, "https://pjtsau.edu.in", ["crop_advice"], None),
    ("ICAR–Indian Institute of Rice Research (IIRR)", "icar_institute", "Telangana", "Hyderabad", 17.320, 78.396, "https://icar-iirr.org", ["rice"], "ICAR"),
    ("ICAR–Indian Institute of Millets Research (IIMR)", "icar_institute", "Telangana", "Hyderabad", 17.322, 78.398, "https://millets.res.in", ["millets"], "ICAR"),
    ("ICAR–Central Research Institute for Dryland Agriculture (CRIDA)", "icar_institute", "Telangana", "Hyderabad", 17.330, 78.510, "https://icar-crida.res.in", ["dryland_farming"], "ICAR"),
    ("Acharya N.G. Ranga Agricultural University (ANGRAU)", "agri_university", "Andhra Pradesh", "Guntur", 16.306, 80.436, "https://angrau.ac.in", ["crop_advice"], None),
    ("Tamil Nadu Agricultural University (TNAU)", "agri_university", "Tamil Nadu", "Coimbatore", 11.013, 76.931, "https://tnau.ac.in", ["crop_advice"], None),
    ("University of Agricultural Sciences, Bengaluru (GKVK)", "agri_university", "Karnataka", "Bengaluru Urban", 13.079, 77.580, "https://uasbangalore.edu.in", ["crop_advice"], None),
    ("Kerala Agricultural University (KAU)", "agri_university", "Kerala", "Thrissur", 10.544, 76.281, "https://kau.in", ["crop_advice"], None),
    ("Mahatma Phule Krishi Vidyapeeth (MPKV), Rahuri", "agri_university", "Maharashtra", "Ahmednagar", 19.392, 74.650, "https://mpkv.ac.in", ["crop_advice"], None),
    ("Punjab Agricultural University (PAU)", "agri_university", "Punjab", "Ludhiana", 30.901, 75.807, "https://pau.edu", ["crop_advice"], None),
    ("CCS Haryana Agricultural University (HAU)", "agri_university", "Haryana", "Hisar", 29.150, 75.700, "https://hau.ac.in", ["crop_advice"], None),
    ("G.B. Pant University of Agriculture and Technology", "agri_university", "Uttarakhand", "Udham Singh Nagar", 29.022, 79.490, "https://gbpuat.ac.in", ["crop_advice"], None),
    ("ICAR–Indian Agricultural Research Institute (IARI), Pusa", "icar_institute", "Delhi", "New Delhi", 28.637, 77.167, "https://iari.res.in", ["crop_advice"], "ICAR"),
    # national resources (no single location)
    ("Kisan Call Centre (toll-free farmer helpline)", "extension_office", NATIONAL, None, None, None, None, ["crop_advice"], "Department of Agriculture & Farmers Welfare"),
    ("KVK Portal — find your district's Krishi Vigyan Kendra", "kvk", NATIONAL, None, None, None, "https://www.icar.org.in/en/krishi-vigyan-kendras", ["crop_advice"], "ICAR"),
    ("Soil Health Card portal — soil testing labs and cards", "soil_testing_lab", NATIONAL, None, None, None, "https://soilhealth.dac.gov.in", ["soil"], "Department of Agriculture & Farmers Welfare"),
]
PHONES = {
    "Kisan Call Centre (toll-free farmer helpline)": "1800-180-1551",
    # icar-iirr.org/index.php/en/institute-contact-details ("Phone: 040-24591241")
    "ICAR–Indian Institute of Rice Research (IIRR)": "040-24591241",
    # icar-crida.res.in home page, Contact Us block ("Phone: +91 -040 24532243, 24530161")
    "ICAR–Central Research Institute for Dryland Agriculture (CRIDA)": "040-24532243, 040-24530161",
    # angrau.ac.in footer ("Farmer call Center : 1800-425-0430")
    "Acharya N.G. Ranga Agricultural University (ANGRAU)": "1800-425-0430",
    # tnau.ac.in/contact-us ("Tel: 0422 6611200")
    "Tamil Nadu Agricultural University (TNAU)": "0422-6611200",
    # uasbangalore.edu.in/en/contact-us, Registrar ("+91-80-2333 0153 / 2333 0984")
    "University of Agricultural Sciences, Bengaluru (GKVK)": "080-23330153, 080-23330984",
    # kau.in/contact footer (first of the listed numbers, "+91-487-2438011")
    "Kerala Agricultural University (KAU)": "0487-2438011",
    # mpkv.ac.in footer ("02426 - 243216")
    "Mahatma Phule Krishi Vidyapeeth (MPKV), Rahuri": "02426-243216",
    # pau.edu footer, The Registrar ("+91-161-2400955")
    "Punjab Agricultural University (PAU)": "0161-2400955",
    # hau.ac.in/contact-us, Registrar ("01662-234613(O)")
    "CCS Haryana Agricultural University (HAU)": "01662-234613",
    # gbpuat.ac.in footer ("Telephone: 05944–233349 / 233350")
    "G.B. Pant University of Agriculture and Technology": "05944-233349, 05944-233350",
    # millets.res.in/contactUs.php, Main Centre ("General No. : +91 - 040 - 2459 9300")
    "ICAR–Indian Institute of Millets Research (IIMR)": "040-24599300",
    # iari.res.in home page ("Pusa Helpline: 011-25841670 / 25841039")
    "ICAR–Indian Agricultural Research Institute (IARI), Pusa": "011-25841670, 011-25841039",
}
EMAILS = {
    "ICAR–Indian Institute of Rice Research (IIRR)": "iirricar@gmail.com",  # listed as the Director's e-mail on the official contact page
    "ICAR–Central Research Institute for Dryland Agriculture (CRIDA)": "director.crida@icar.org.in",
    "Acharya N.G. Ranga Agricultural University (ANGRAU)": "farmercallcentre@angrau.ac.in",  # the farmer call centre's own address
    "Tamil Nadu Agricultural University (TNAU)": "info@tnau.ac.in",
    "University of Agricultural Sciences, Bengaluru (GKVK)": "registrar@uasbangalore.edu.in",
    "Mahatma Phule Krishi Vidyapeeth (MPKV), Rahuri": "registrar.mpkv@nic.in",
    "CCS Haryana Agricultural University (HAU)": "regi@hau.ac.in",
    "G.B. Pant University of Agriculture and Technology": "registrar@gbpuat.ac.in",  # printed as registrar[at]gbpuat[dot]ac[dot]in
    "ICAR–Indian Institute of Millets Research (IIMR)": "millets.icar@nic.in",  # the institute's shared address, not a person's
}
# Official pages that list every department / staff contact. Staff change often, so their personal numbers are NOT copied here;
# the card links to the institution's own page instead, which they keep up to date.
CONTACT_PAGES = {
    "ICAR–Indian Institute of Millets Research (IIMR)": "https://millets.res.in/contactUs.php",
    "ICAR–Indian Institute of Rice Research (IIRR)": "https://icar-iirr.org/index.php/en/institute-contact-details",
    "Tamil Nadu Agricultural University (TNAU)": "https://tnau.ac.in/contact-us/",
    "University of Agricultural Sciences, Bengaluru (GKVK)": "https://www.uasbangalore.edu.in/en/contact-us/",
    "Kerala Agricultural University (KAU)": "https://kau.in/contact",
    "Mahatma Phule Krishi Vidyapeeth (MPKV), Rahuri": "https://mpkv.ac.in/Officers/Contacts",
    "CCS Haryana Agricultural University (HAU)": "https://hau.ac.in/contact-us",
}
# Not found on the official sites (left empty on purpose): PJTSAU (site does not open), KAU / PAU / IARI e-mail,
# the KVK and Soil Health Card portals (no helpline printed).


# Links that have moved: existing directory rows still pointing at the old address are updated on start-up.
# Only rows with exactly the old link are changed, so anything an admin has edited is left alone.
MOVED_LINKS = {
    "https://kvk.icar.gov.in": "https://www.icar.org.in/en/krishi-vigyan-kendras",
}


def seed_directory(db) -> int:
    from sqlalchemy import select
    from app.models import SupportCentre

    for old, new in MOVED_LINKS.items():
        for c in db.scalars(select(SupportCentre).where(SupportCentre.website == old)):
            c.website = new
            if c.source_url == old:
                c.source_url = new
    for c in db.scalars(select(SupportCentre).where(SupportCentre.name.in_(list(PHONES) + list(EMAILS)))):
        if not c.phone and PHONES.get(c.name):
            c.phone = PHONES[c.name]
        if not c.email and EMAILS.get(c.name):
            c.email = EMAILS[c.name]
    for c in db.scalars(select(SupportCentre).where(SupportCentre.name.in_(list(CONTACT_PAGES)))):
        if c.source_url in (None, c.website):  # still the seeded value: point it at the full contact page
            c.source_url = CONTACT_PAGES[c.name]
    have = {n for (n,) in db.execute(select(SupportCentre.name))}
    added = 0
    for name, kind, state, district, lat, lon, site, expertise, parent in CENTRES:
        if name in have:
            continue
        db.add(SupportCentre(name=name, centre_type=kind, parent_organisation=parent, state=state, district=district, latitude=lat, longitude=lon,
                             website=site, phone=PHONES.get(name), email=EMAILS.get(name), expertise=expertise, crops=[], source_name=SRC, source_url=CONTACT_PAGES.get(name, site),
                             verification_status="unverified"))
        added += 1
    return added
