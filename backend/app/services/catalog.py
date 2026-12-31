"""A curated list of employers with engineering, data and embedded teams in India, and where their jobs live.

`sources` are tokens the discovery job reads automatically (see sources.parse_source). Companies with no
source run their own careers portals that can't be read automatically: the app links to the portal, and
that portal's job-alert emails are picked up from Gmail. `auto:<name>` means the platform is looked up the
first time discovery runs (and re-checked weekly if nothing is found).

Board names were checked in November 2026 against each platform's public job API, and Workday site names
(with their exact capitalisation) against each tenant's robots.txt. Sites whose robots.txt asks automated
tools to stay away are listed as portals instead. Companies move platforms now and then; the Sources tab on
Discover shows any that stopped working.
"""

from dataclasses import dataclass, replace
from datetime import date, timedelta
from urllib.parse import urlencode

from .catalog_boards import BOARDS
from .catalog_yc import YC

GROUPS = [
    ("big_tech", "Big tech"),
    ("semis", "Semiconductors & EDA"),
    ("embedded", "Embedded, automotive & industrial"),
    ("india_product", "Indian product companies"),
    ("fintech", "Fintech, banking & finance"),
    ("software", "Global software & SaaS"),
    ("ai", "AI & data science"),
    ("quant", "Quant & trading"),
    ("yc", "Y Combinator startups hiring in India"),
    ("more", "More employers, from public board lists"),
    ("alerts", "No public feed: covered by alerts and Google"),
]


@dataclass(frozen=True)
class Company:
    id: str
    name: str
    group: str
    hubs: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    portal: str | None = None
    default: bool = True  # selected unless you change your list
    note: str = ""
    added: str = ""  # the day it joined the list, for the "new employers" button in Settings


def C(id, name, group, hubs="", sources=(), portal=None, default=True, note="", added=""):  # noqa: N802 - table helper
    return Company(id, name, group, tuple(h.strip() for h in hubs.split(",") if h.strip()), tuple(sources), portal, default, note,
                   added=added)


NEW_FOR_DAYS = 60


def is_new(c: Company, today: date | None = None) -> bool:
    """Joined the list in the last NEW_FOR_DAYS days, so Settings offers to tick it."""
    return c.added > ((today or date.today()) - timedelta(days=NEW_FOR_DAYS)).isoformat()


WD = "workday:"
OPTED_OUT = "Its careers site asks automated tools not to read it: create a job alert there and the emails come in through Gmail."
NO_READER = "Its careers site can't be read automatically: create a job alert there and the emails come in through Gmail."
CAMPUS = "2027-01-01"  # employers that hire engineers at Kush's campus (docs/source-coverage.md says which had been read by then)
CATALOG: list[Company] = [
    # ------------------------------------------------------------ big tech
    C("microsoft", "Microsoft", "big_tech", "Noida, Hyderabad, Bengaluru", ["eightfold:microsoft.com"]),
    C("amazon", "Amazon & AWS", "big_tech", "Bengaluru, Hyderabad, Chennai, Gurugram", ["amazon"]),
    C("google", "Google", "big_tech", "Gurugram, Bengaluru, Hyderabad", ["googlecareers:india"],
      portal="https://www.google.com/about/careers/applications/jobs/results/?location=India",
      note="Reads the first 20 results of a search for each of your roles (its robots.txt keeps tools off page 2 onwards); "
           "a job alert on Google Careers adds the rest.", added="2026-12-21"),
    C("apple", "Apple", "big_tech", "Bengaluru, Hyderabad", portal="https://jobs.apple.com/en-in/search?location=india-INDC",
      note="Save a search on Apple Jobs to get alert emails."),
    C("meta", "Meta", "big_tech", "Bengaluru, Gurugram, Hyderabad", portal="https://www.metacareers.com/jobs"),
    C("adobe", "Adobe", "big_tech", "Noida, Bengaluru", [WD + "adobe.wd5/external_experienced"]),
    C("salesforce", "Salesforce", "big_tech", "Hyderabad, Bengaluru",
      [WD + "salesforce.wd12/External_Career_Site", WD + "salesforce.wd12/Futureforce_NewGradRoles",
       WD + "salesforce.wd12/Futureforce_Internships"]),
    C("atlassian", "Atlassian", "big_tech", "Bengaluru", ["auto:atlassian"],
      portal="https://www.atlassian.com/company/careers/all-jobs"),
    C("walmart", "Walmart Global Tech", "big_tech", "Bengaluru, Chennai", portal="https://careers.walmart.com/", note=NO_READER),
    C("cisco", "Cisco", "big_tech", "Bengaluru", [WD + "cisco.wd5/Cisco_Careers"]),
    C("autodesk", "Autodesk", "big_tech", "Bengaluru, Pune", [WD + "autodesk.wd1/Ext", WD + "autodesk.wd1/uni", "eightfold:autodesk.com"]),
    C("workday", "Workday", "big_tech", "Pune, Chennai", [WD + "workday.wd5/Workday", WD + "workday.wd5/Workday_Early_Career"]),
    C("dell", "Dell Technologies", "big_tech", "Bengaluru, Hyderabad", ["oracle:enterpriseplatform.dell.com/careers"], added="2026-12-21"),
    C("hp", "HP", "big_tech", "Bengaluru", [WD + "hp.wd5/ExternalCareerSite"]),
    C("hpe", "Hewlett Packard Enterprise", "big_tech", "Bengaluru", [WD + "hpe.wd5/Jobsathpe"]),
    C("target", "Target", "big_tech", "Bengaluru", [WD + "target.wd5/targetcareers"]),
    C("lowes", "Lowe's", "big_tech", "Bengaluru", portal="https://lowes.wd5.myworkdayjobs.com/LWS_External_CS", note=OPTED_OUT),
    C("agoda", "Agoda", "big_tech", "Gurugram", ["greenhouse:agoda"]),
    C("grab", "Grab", "big_tech", "Bengaluru", portal="https://grab.wd3.myworkdayjobs.com/Careers", note=NO_READER),
    C("uber", "Uber", "big_tech", "Bengaluru, Hyderabad", portal="https://www.uber.com/global/en/careers/list/"),
    C("oracle", "Oracle", "big_tech", "Bengaluru, Hyderabad, Noida", ["oracle:eeho.fa.us2.oraclecloud.com/CX_45001"]),
    C("ibm", "IBM", "big_tech", "Bengaluru, Pune, Gurugram", portal="https://www.ibm.com/careers/search"),
    C("sap", "SAP", "big_tech", "Bengaluru, Gurugram", portal="https://jobs.sap.com/"),
    C("linkedin", "LinkedIn", "big_tech", "Bengaluru, Gurugram", portal="https://careers.linkedin.com/"),
    C("expedia", "Expedia Group", "big_tech", "Gurugram, Bengaluru", [WD + "expedia.wd108/search"], added="2026-12-21"),
    # ------------------------------------------------------------ semiconductors & EDA
    C("nvidia", "NVIDIA", "semis", "Bengaluru, Pune, Hyderabad", [WD + "nvidia.wd5/NVIDIAExternalCareerSite", "eightfold:nvidia.com"]),
    C("intel", "Intel", "semis", "Bengaluru", [WD + "intel.wd1/External"]),
    C("qualcomm", "Qualcomm", "semis", "Noida, Bengaluru, Hyderabad, Chennai", ["eightfold:qualcomm.com"],
      portal="https://careers.qualcomm.com/careers"),
    C("samsung", "Samsung (SRI & Semiconductor India)", "semis", "Noida, Delhi, Bengaluru", [WD + "sec.wd3/Samsung_Careers"]),
    C("micron", "Micron", "semis", "Hyderabad, Bengaluru", [WD + "micron.wd1/External", "eightfold:micron.com"]),
    C("cadence", "Cadence", "semis", "Noida, Bengaluru",
      [WD + "cadence.wd1/External_Careers", WD + "cadence.wd1/Univ_Careers", WD + "cadence.wd1/University_Talent_Intern",
       WD + "cadence.wd1/University_Talent_NCG"]),
    C("nxp", "NXP Semiconductors", "semis", "Noida, Bengaluru, Hyderabad",  # its Workday site sits behind a bot check
      portal="https://nxp.myworkdayjobs.com/careers", note=NO_READER),
    C("analogdevices", "Analog Devices", "semis", "Bengaluru, Hyderabad", [WD + "analogdevices.wd1/External"]),
    C("marvell", "Marvell", "semis", "Bengaluru, Pune, Hyderabad", [WD + "marvell.wd1/MarvellCareers"]),
    C("broadcom", "Broadcom", "semis", "Bengaluru, Chennai, Pune", [WD + "broadcom.wd1/External_Career"]),
    C("amat", "Applied Materials", "semis", "Bengaluru, Chennai", [WD + "amat.wd1/External"]),
    C("globalfoundries", "GlobalFoundries", "semis", "Bengaluru", [WD + "globalfoundries.wd1/External"]),
    C("westerndigital", "Western Digital", "semis", "Bengaluru", ["smartrecruiters:WesternDigital"]),
    C("microchip", "Microchip Technology", "semis", "Bengaluru, Chennai, Hyderabad", [WD + "microchiphr.wd5/External"]),
    C("onsemi", "onsemi", "semis", "Bengaluru", ["oracle:hctz.fa.us2.oraclecloud.com/CX_1001"]),
    C("coherent", "Coherent", "semis", "Hyderabad", ["oracle:hcwp.fa.us2.oraclecloud.com/CX_8001"],  # its India site
      portal="https://www.coherent.com/company/careers/job-search"),
    C("silabs", "Silicon Labs", "semis", "Hyderabad", [WD + "silabs.wd1/SiliconLabsCareers"]),
    C("altera", "Altera", "semis", "Bengaluru", [WD + "altera.wd1/Altera"]),
    C("amd", "AMD", "semis", "Bengaluru, Hyderabad", ["jibe:careers.amd.com"]),
    C("ti", "Texas Instruments", "semis", "Bengaluru", ["oracle:edbz.fa.us2.oraclecloud.com/CX"]),
    C("synopsys", "Synopsys", "semis", "Noida, Bengaluru, Hyderabad", ["radancy:careers.synopsys.com"],
      portal="https://careers.synopsys.com/"),
    C("renesas", "Renesas", "semis", "Noida, Bengaluru, Hyderabad", ["smartrecruiters:RenesasElectronics"]),
    C("st", "STMicroelectronics", "semis", "Greater Noida, Bengaluru", ["eightfold:stmicroelectronics.com"]),
    C("infineon", "Infineon", "semis", "Bengaluru", ["eightfold:infineon.com"]),
    C("mediatek", "MediaTek", "semis", "Noida, Bengaluru", ["site:mediatek"], added="2026-12-21"),
    C("arm", "Arm", "semis", "Bengaluru, Noida", ["radancy:careers.arm.com"], portal="https://careers.arm.com/"),
    C("sandisk", "Sandisk", "semis", "Bengaluru", portal="https://avature.sandisk.com/Careers", note=NO_READER),
    C("siemens-eda", "Siemens EDA", "semis", "Noida, Bengaluru", portal="https://jobs.siemens.com/careers"),
    C("lamresearch", "Lam Research", "semis", "Bengaluru", ["eightfold:lamresearch.com"], added=CAMPUS),
    C("kla", "KLA", "semis", "Chennai", [WD + "kla.wd1/Search", WD + "kla.wd1/UR"], added=CAMPUS),
    # ------------------------------------------------------------ embedded, automotive & industrial
    C("bosch", "Bosch", "embedded", "Bengaluru, Coimbatore, Hyderabad, Pune", ["smartrecruiters:BoschGroup"]),
    C("harman", "HARMAN", "embedded", "Bengaluru, Gurugram, Pune", portal="https://harman.wd3.myworkdayjobs.com/HARMAN",
      note=OPTED_OUT),
    C("ciena", "Ciena", "embedded", "Gurugram, Bengaluru", [WD + "ciena.wd5/Careers"]),
    C("netradyne", "Netradyne", "embedded", "Bengaluru", ["greenhouse:netradyne"]),
    C("aptiv", "Aptiv", "embedded", "Bengaluru", [WD + "aptiv.wd5/APTIV_CAREERS"]),
    C("motorola", "Motorola Solutions", "embedded", "Bengaluru, Hyderabad", [WD + "motorolasolutions.wd5/Careers"]),
    C("ge-aerospace", "GE Aerospace", "embedded", "Bengaluru", [WD + "geaerospace.wd5/GE_ExternalSite"]),
    C("gehc", "GE HealthCare", "embedded", "Bengaluru", [WD + "gehc.wd5/GEHC_ExternalSite"]),
    C("philips", "Philips", "embedded", "Bengaluru, Pune", [WD + "philips.wd3/jobs-and-careers"]),
    C("boeing", "Boeing", "embedded", "Bengaluru, Chennai", [WD + "boeing.wd1/EXTERNAL_CAREERS"]),
    C("rollsroyce", "Rolls-Royce", "embedded", "Bengaluru, Pune",
      [WD + "rollsroyce.wd3/professional", WD + "rollsroyce.wd3/Intern_Graduate"]),
    C("thales", "Thales", "embedded", "Noida, Gurugram, Bengaluru", portal="https://thales.wd3.myworkdayjobs.com/Careers",
      note=OPTED_OUT),
    C("abb", "ABB", "embedded", "Bengaluru", portal="https://abb.wd3.myworkdayjobs.com/External_Career_Page", note=OPTED_OUT),
    C("xylem", "Xylem", "embedded", "Vadodara", portal="https://xylem.wd5.myworkdayjobs.com/xylem-careers", note=OPTED_OUT),
    C("rockwell", "Rockwell Automation", "embedded", "Bengaluru, Pune, Noida",
      [WD + "rockwellautomation.wd1/External_Rockwell_Automation",
       WD + "rockwellautomation.wd1/External-Rockwell-Automation-Early-Careers"]),
    C("sony", "Sony", "embedded", "Bengaluru", [WD + "sonyglobal.wd1/SonyGlobalCareers"]),
    C("valeo", "Valeo", "embedded", "Chennai", [WD + "valeo.wd3/valeo_jobs"]),
    C("ather", "Ather Energy", "embedded", "Bengaluru", ["auto:atherenergy"]),
    C("ericsson", "Ericsson", "embedded", "Gurugram, Noida, Bengaluru, Chennai, Pune, Kolkata", ["eightfold:ericsson.com"]),
    C("nokia", "Nokia", "embedded", "Bengaluru, Chennai, Noida, Gurugram",
      ["oracle:fa-evmr-saasfaprod1.fa.ocs.oraclecloud.com/CX_1"]),
    C("emerson", "Emerson", "embedded", "Pune, Chennai, Mumbai", ["oracle:hdjq.fa.us2.oraclecloud.com/CX_1"]),
    C("eaton", "Eaton", "embedded", "Pune, Hyderabad", ["eightfold:eaton.com"]),
    C("schneider", "Schneider Electric", "embedded", "Bengaluru, Gurugram, Mumbai", ["jibe:careers.se.com"]),
    C("hitachi", "Hitachi & Hitachi Energy", "embedded", "Bengaluru, Chennai, Hyderabad", [WD + "hitachi.wd1/hitachi"]),
    C("medtronic", "Medtronic", "embedded", "Hyderabad", [WD + "medtronic.wd1/MedtronicCareers"]),
    C("honeywell", "Honeywell", "embedded", "Bengaluru, Gurugram, Hyderabad, Pune", ["oracle:ibqbjb.fa.ocs.oraclecloud.com/Honeywell"], added="2026-12-21"),
    C("tataelxsi", "Tata Elxsi", "embedded", "Bengaluru, Pune, Trivandrum", ["site:tataelxsi"], added="2026-12-21"),
    C("kpit", "KPIT", "embedded", "Pune, Bengaluru", portal="https://www.kpit.com/careers/"),
    C("gevernova", "GE Vernova", "embedded", "Hyderabad, Bengaluru", [WD + "gevernova.wd5/Vernova_ExternalSite"], added=CAMPUS),
    C("itron", "Itron", "embedded", "Bengaluru", [WD + "itron.wd5/Itron"], added=CAMPUS),
    C("mavenir", "Mavenir", "embedded", "Bengaluru, Gurugram", [WD + "mavenir.wd1/Mavenir_Careers"], added=CAMPUS),
    C("wabtec", "Wabtec", "embedded", "Bengaluru", ["smartrecruiters:wabtec"], added=CAMPUS),
    C("espressif", "Espressif Systems", "embedded", "Pune", ["smartrecruiters:espressifsystems"], added=CAMPUS),
    C("addverb", "Addverb", "embedded", "Noida", portal="https://careers.addverb.com/", note=NO_READER, added=CAMPUS),
    C("barco", "Barco", "embedded", "Noida", portal="https://jobs.barco.com/", note=NO_READER, added=CAMPUS),
    C("greyorange", "GreyOrange", "embedded", "Gurugram", portal="https://www.greyorange.com/careers/", note=NO_READER, added=CAMPUS),
    C("slb", "SLB", "embedded", "Pune", portal="https://careers.slb.com/", note=NO_READER, added=CAMPUS),
    # ------------------------------------------------------------ Indian product companies
    C("eternal", "Zomato (Eternal, Blinkit)", "india_product", "Gurugram", ["auto:zomato"],
      portal="https://www.zomato.com/careers"),
    C("swiggy", "Swiggy", "india_product", "Bengaluru", ["auto:swiggy"], portal="https://careers.swiggy.com/"),
    C("meesho", "Meesho", "india_product", "Bengaluru", ["lever:meesho"]),
    C("myntra", "Myntra", "india_product", "Bengaluru", ["auto:myntra"], portal="https://careers.myntra.com/"),
    C("dreamsports", "Dream11 (Dream Sports)", "india_product", "Mumbai", ["auto:dreamsports"]),
    C("inmobi", "InMobi", "india_product", "Bengaluru", ["greenhouse:inmobi"]),
    C("glance", "Glance", "india_product", "Bengaluru", ["greenhouse:glance"]),
    C("innovaccer", "Innovaccer", "india_product", "Noida", ["workable:innovaccer-analytics"],
      portal="https://innovaccer.com/careers/jobs"),
    C("sprinklr", "Sprinklr", "india_product", "Gurugram",
      [WD + "sprinklr.wd1/careers", WD + "sprinklr.wd1/intern_newgrad"]),
    C("postman", "Postman", "india_product", "Bengaluru, Hyderabad", [WD + "postman.wd108/careers"],
      portal="https://www.postman.com/company/careers/"),
    C("browserstack", "BrowserStack", "india_product", "Mumbai", [WD + "browserstack.wd3/External"]),
    C("druva", "Druva", "india_product", "Pune", ["greenhouse:druva"]),
    C("tekion", "Tekion", "india_product", "Bengaluru, Chennai", ["auto:tekion"]),
    C("clevertap", "CleverTap", "india_product", "Mumbai, Bengaluru", ["auto:clevertap"]),
    C("mindtickle", "Mindtickle", "india_product", "Pune", ["lever:mindtickle"]),
    C("rippling", "Rippling", "india_product", "Bengaluru, Pune", ["rippling:rippling"], added="2026-12-21"),
    C("thoughtspot", "ThoughtSpot", "india_product", "Bengaluru", ["rippling:thoughtspot"], added="2026-12-21"),
    C("mixpanel", "Mixpanel", "india_product", "Bengaluru", ["greenhouse:mixpanel"], added="2026-12-21"),
    C("saucelabs", "Sauce Labs", "india_product", "Bengaluru", ["greenhouse:saucelabs"], added="2026-12-21"),
    C("fourkites", "FourKites", "india_product", "Chennai", ["greenhouse:fourkites"], added="2026-12-21"),
    C("ixigo", "ixigo", "india_product", "Gurugram", ["smartrecruiters:ixigo"], added="2026-12-21"),
    C("pocketfm", "Pocket FM", "india_product", "Gurugram, Bengaluru", ["lever:pocketfm"], added="2026-12-21"),
    C("mykaarma", "myKaarma", "india_product", "Gurugram", ["rippling:mykaarma"], added="2026-12-21"),
    C("zeotap", "Zeotap", "india_product", "Bengaluru", ["recruitee:zeotap"], added="2026-12-21"),
    C("freecharge", "Freecharge", "fintech", "Gurugram", ["smartrecruiters:freecharge"], added="2026-12-22"),
    C("lendingkart", "Lendingkart", "fintech", "Bengaluru", ["smartrecruiters:lendingkart"], added="2026-12-22"),
    C("unacademy", "Unacademy", "india_product", "Bengaluru", ["smartrecruiters:unacademy"], added="2026-12-22"),
    C("abhibus", "AbhiBus", "india_product", "Hyderabad", ["smartrecruiters:abhibus"], added="2026-12-22"),
    C("continental", "Continental", "embedded", "Bengaluru", ["smartrecruiters:continental"], added="2026-12-22"),
    C("jfrog", "JFrog", "software", "Bengaluru", ["greenhouse:jfrog"], added="2026-12-22"),
    C("clearwateranalytics", "Clearwater Analytics", "fintech", "Pune, Noida", ["greenhouse:clearwater"], added="2026-12-22"),
    C("vonage", "Vonage", "software", "Bengaluru", ["greenhouse:vonage"], added="2026-12-22"),
    C("icertis", "Icertis", "india_product", "Pune", ["auto:icertis"]),
    C("yellowai", "Yellow.ai", "india_product", "Bengaluru", ["auto:yellowai"]),
    C("uniphore", "Uniphore", "india_product", "Chennai, Bengaluru", ["auto:uniphore"]),
    C("observeai", "Observe.AI", "india_product", "Bengaluru", ["greenhouse:observeai"]),
    C("porter", "Porter", "india_product", "Bengaluru"),
    C("curefit", "cult.fit", "india_product", "Bengaluru", ["auto:curefit"]),
    C("plivo", "Plivo", "india_product", "Bengaluru", ["auto:plivo"]),
    C("fynd", "Fynd", "india_product", "Mumbai", ["auto:fynd"]),
    C("scaler", "Scaler", "india_product", "Bengaluru", ["ashby:scaler"]),
    C("zepto", "Zepto", "india_product", "Mumbai, Bengaluru", ["auto:zepto"]),
    C("cars24", "CARS24", "india_product", "Gurugram", ["auto:cars24"]),
    C("lenskart", "Lenskart", "india_product", "Gurugram, Bengaluru", ["auto:lenskart"]),
    C("urbancompany", "Urban Company", "india_product", "Gurugram", ["auto:urbancompany"]),
    C("delhivery", "Delhivery", "india_product", "Gurugram", ["auto:delhivery"]),
    C("policybazaar", "PolicyBazaar", "india_product", "Gurugram", ["auto:policybazaar"]),
    C("freshworks", "Freshworks", "india_product", "Chennai, Bengaluru", ["auto:freshworks"]),
    C("chargebee", "Chargebee", "india_product", "Chennai", ["auto:chargebee"]),
    C("hasura", "Hasura", "india_product", "Bengaluru", ["auto:hasura"]),
    C("sharechat", "ShareChat", "india_product", "Bengaluru, Gurugram", ["auto:sharechat"]),
    C("flipkart", "Flipkart", "india_product", "Bengaluru", portal="https://www.flipkartcareers.com/"),
    C("makemytrip", "MakeMyTrip", "india_product", "Gurugram, Bengaluru", ["site:makemytrip"], added="2026-12-21"),
    C("infoedge", "Info Edge (Naukri)", "india_product", "Noida", portal="https://careers.infoedge.in/"),
    C("zoho", "Zoho", "india_product", "Chennai", ["zohorecruit:careers.zohocorp.com"], added="2026-12-21"),
    C("shipsy", "Shipsy", "india_product", "Gurugram", ["smartrecruiters:Shipsy"], added=CAMPUS),
    C("junglee", "Junglee Games", "india_product", "Bengaluru, Gurugram", [WD + "flutterbe.wd3/Junglee_Games"], added=CAMPUS),
    C("headout", "Headout", "india_product", "Bengaluru", ["ashby:headout"], added=CAMPUS),
    C("ofbusiness", "OfBusiness", "india_product", "Gurugram", added=CAMPUS),
    C("oyo", "OYO", "india_product", "Gurugram", added=CAMPUS),
    C("timesinternet", "Times Internet", "india_product", "Noida, Gurugram", added=CAMPUS),
    C("gokwik", "GoKwik", "india_product", "Gurugram", portal="https://gokwik.keka.com/careers/", note=NO_READER, added=CAMPUS),
    C("justcall", "JustCall (SaaS Labs)", "india_product", "Noida", portal="https://careers.kula.ai/saas-labs", note=NO_READER, added=CAMPUS),
    C("udaan", "udaan", "india_product", "Bengaluru", portal="https://careers.udaan.com/", note=NO_READER, added=CAMPUS),
    # ------------------------------------------------------------ fintech, banking & finance
    C("phonepe", "PhonePe", "fintech", "Bengaluru, Pune", ["auto:phonepe"], portal="https://www.phonepe.com/careers/"),
    C("paytm", "Paytm", "fintech", "Noida, Bengaluru", ["lever:paytm"]),
    C("cred", "CRED", "fintech", "Bengaluru", ["lever:cred"]),
    C("groww", "Groww", "fintech", "Bengaluru", ["greenhouse:groww"]),
    C("zeta", "Zeta", "fintech", "Bengaluru, Hyderabad", ["lever:zeta"]),
    C("jupiter", "Jupiter", "fintech", "Bengaluru, Mumbai"),
    C("fampay", "FamPay", "fintech", "Bengaluru", ["lever:fampay"]),
    C("upstox", "Upstox", "fintech", "Mumbai", ["auto:upstox"]),
    C("navi", "Navi", "fintech", "Bengaluru"),
    C("yubi", "Yubi (CredAvenue)", "fintech", "Chennai"),
    C("razorpay", "Razorpay", "fintech", "Bengaluru", ["auto:razorpay"], portal="https://razorpay.com/jobs/"),
    C("cashfree", "Cashfree Payments", "fintech", "Bengaluru", ["auto:cashfree"]),
    C("juspay", "Juspay", "fintech", "Bengaluru", ["auto:juspay"]),
    C("pinelabs", "Pine Labs", "fintech", "Noida, Bengaluru", ["auto:pinelabs"]),
    C("paypal", "PayPal", "fintech", "Bengaluru, Chennai, Hyderabad", [WD + "paypal.wd1/jobs", "eightfold:paypal.com"]),
    C("visa", "Visa", "fintech", "Bengaluru", [WD + "visa.wd5/Visa", WD + "visa.wd5/Visa_Early_Careers"]),
    C("mastercard", "Mastercard", "fintech", "Pune, Gurugram, Vadodara",
      [WD + "mastercard.wd1/CorporateCareers", WD + "mastercard.wd1/Campus"]),
    C("blackrock", "BlackRock", "fintech", "Gurugram, Mumbai", [WD + "blackrock.wd1/BlackRock_Professional"]),
    C("barclays", "Barclays", "fintech", "Pune, Noida, Chennai", [WD + "barclays.wd3/External_Career_Site_Barclays"]),
    C("deutschebank", "Deutsche Bank", "fintech", "Pune, Bengaluru, Mumbai", [WD + "db.wd3/DBWebsite"]),
    C("fidelity", "Fidelity Investments", "fintech", "Bengaluru, Chennai, Gurugram", [WD + "fmr.wd1/FidelityCareers"]),
    C("nasdaq", "Nasdaq", "fintech", "Bengaluru, Mumbai", [WD + "nasdaq.wd1/Global_External_Site", "greenhouse:nasdaq"]),
    C("lseg", "LSEG", "fintech", "Bengaluru, Hyderabad", [WD + "lseg.wd3/Careers"]),
    C("capitalone", "Capital One", "fintech", "Bengaluru", [WD + "capitalone.wd12/Capital_One"]),
    C("fiserv", "Fiserv", "fintech", "Noida, Pune, Bengaluru", [WD + "fiserv.wd5/EXT"]),
    C("fis", "FIS", "fintech", "Bengaluru, Pune, Chennai", [WD + "fis.wd5/SearchJobs"]),
    C("dbs", "DBS Tech India", "fintech", "Hyderabad", portal="https://dbs.wd3.myworkdayjobs.com/DBS_Careers", note=OPTED_OUT),
    C("jpmorgan", "JPMorgan Chase", "fintech", "Bengaluru, Mumbai, Hyderabad", ["oracle:jpmc.fa.oraclecloud.com/CX_1001"]),
    C("goldman", "Goldman Sachs", "fintech", "Bengaluru, Hyderabad", portal="https://higher.gs.com/"),
    C("morganstanley", "Morgan Stanley", "fintech", "Mumbai, Bengaluru", ["eightfold:morganstanley.com"]),
    C("amex", "American Express", "fintech", "Gurugram, Bengaluru", ["oracle:egug.fa.us2.oraclecloud.com/CX_1"], added="2026-12-21"),
    C("zerodha", "Zerodha", "fintech", "Bengaluru", portal="https://zerodha.com/careers/"),
    C("citi", "Citi", "fintech", "Pune, Chennai, Bengaluru, Gurugram", [WD + "citi.wd5/2"], added=CAMPUS),
    C("wellsfargo", "Wells Fargo", "fintech", "Hyderabad, Bengaluru", [WD + "wf.wd1/WellsFargoJobs"], added=CAMPUS),
    C("hsbc", "HSBC", "fintech", "Pune, Hyderabad, Bengaluru", ["eightfold:hsbc.com"], added=CAMPUS),
    C("bny", "BNY", "fintech", "Pune, Chennai", ["oracle:eofe.fa.us2.oraclecloud.com/CX_1001"], added=CAMPUS),
    C("northerntrust", "Northern Trust", "fintech", "Bengaluru, Pune", [WD + "ntrs.wd1/northerntrust"], added=CAMPUS),
    C("synchrony", "Synchrony", "fintech", "Hyderabad", [WD + "synchronyfinancial.wd5/careers"], added=CAMPUS),
    C("vanguard", "Vanguard", "fintech", "Hyderabad", [WD + "vanguard.wd5/vanguard_external"], added=CAMPUS),
    C("fico", "FICO", "fintech", "Bengaluru", [WD + "fico.wd1/External"], added=CAMPUS),
    C("experian", "Experian", "fintech", "Hyderabad, Mumbai", ["smartrecruiters:Experian"], added=CAMPUS),
    C("q2", "Q2", "fintech", "Bengaluru", [WD + "q2ebanking.wd5/Q2"], added=CAMPUS),
    C("payu", "PayU", "fintech", "Gurugram, Bengaluru", portal="https://careers.payu.in/", note=NO_READER, added=CAMPUS),
    C("biz2x", "Biz2X", "fintech", "Noida", portal="https://www.biz2x.com/india/careers/job-openings/", note=OPTED_OUT, added=CAMPUS),
    C("indmoney", "INDmoney", "fintech", "Gurugram", portal="https://www.indmoney.com/careers", note=NO_READER, added=CAMPUS),
    C("slice", "slice", "fintech", "Bengaluru", portal="https://slice.bank.in/careers/open-positions", note=NO_READER, added=CAMPUS),
    # ------------------------------------------------------------ global software & SaaS
    C("databricks", "Databricks", "software", "Bengaluru", ["greenhouse:databricks"]),
    C("stripe", "Stripe", "software", "Bengaluru", ["greenhouse:stripe"]),
    C("rubrik", "Rubrik", "software", "Bengaluru", ["greenhouse:rubrik"]),
    C("glean", "Glean", "software", "Bengaluru", ["greenhouse:gleanwork"]),
    C("zscaler", "Zscaler", "software", "Bengaluru, Mohali", ["greenhouse:zscaler"]),
    C("cohesity", "Cohesity", "software", "Bengaluru, Pune", portal="https://cohesity.wd5.myworkdayjobs.com/Cohesity_Careers",
      note=OPTED_OUT),
    C("purestorage", "Pure Storage (Everpure)", "software", "Bengaluru", ["greenhouse:purestorage"]),
    C("samsara", "Samsara", "software", "Bengaluru", ["greenhouse:samsara"]),
    C("mongodb", "MongoDB", "software", "Gurugram, Bengaluru", ["greenhouse:mongodb"]),
    C("okta", "Okta", "software", "Bengaluru", ["greenhouse:okta"]),
    C("twilio", "Twilio", "software", "Bengaluru", ["greenhouse:twilio"]),
    C("elastic", "Elastic", "software", "Bengaluru (remote)", ["greenhouse:elastic"]),
    C("crowdstrike", "CrowdStrike", "software", "Bengaluru, Pune", [WD + "crowdstrike.wd5/crowdstrikecareers"]),
    C("zendesk", "Zendesk", "software", "Bengaluru, Pune", [WD + "zendesk.wd1/zendesk"]),
    C("guidewire", "Guidewire", "software", "Bengaluru", [WD + "guidewire.wd5/external"]),
    C("gartner", "Gartner", "software", "Gurugram", [WD + "gartner.wd5/EXT"]),
    # Its Greenhouse board closed (Dec 2026); jobs now load inside thoughtworks.com, with no public feed.
    C("thoughtworks", "Thoughtworks", "software", "Gurugram, Pune, Bengaluru, Chennai", ["ashby:thoughtworks"], added="2026-12-21"),
    C("alphasense", "AlphaSense", "software", "Pune", ["greenhouse:alphasense"]),
    C("hackerrank", "HackerRank", "software", "Bengaluru", ["greenhouse:hackerrank"]),
    C("coinbase", "Coinbase", "software", "Remote (India)", ["greenhouse:coinbase"]),
    C("nielsen", "Nielsen", "software", "Gurugram, Bengaluru, Mumbai", ["smartrecruiters:TheNielsenCompany"]),
    C("servicenow", "ServiceNow", "software", "Hyderabad, Bengaluru", ["smartrecruiters:ServiceNow"]),
    C("nutanix", "Nutanix", "software", "Bengaluru, Pune", portal="https://careers.nutanix.com/"),
    C("ea", "Electronic Arts", "software", "Hyderabad", portal="https://jobs.ea.com/"),
    C("bloomberg", "Bloomberg", "software", "Mumbai, Pune", portal="https://www.bloomberg.com/company/careers/"),
    C("arista", "Arista Networks", "software", "Bengaluru, Pune, Chennai", ["smartrecruiters:AristaNetworks"], added=CAMPUS),
    C("netapp", "NetApp", "software", "Bengaluru", ["eightfold:netapp.com"], added=CAMPUS),
    C("akamai", "Akamai", "software", "Bengaluru", ["oracle:fa-extu-saasfaprod1.fa.ocs.oraclecloud.com/CX_1"], added=CAMPUS),
    C("f5", "F5", "software", "Hyderabad, Bengaluru", [WD + "ffive.wd5/f5jobs"], added=CAMPUS),
    C("comcast", "Comcast", "software", "Chennai", [WD + "comcast.wd115/Comcast_Careers"], added=CAMPUS),
    C("blueyonder", "Blue Yonder", "software", "Hyderabad, Bengaluru", [WD + "jda.wd5/JDA_Careers"], added=CAMPUS),
    C("amadeus", "Amadeus", "software", "Bengaluru", [WD + "amadeus.wd3/jobs"], added=CAMPUS),
    C("ncrvoyix", "NCR Voyix", "software", "Hyderabad, Chennai", [WD + "ncr.wd1/ext_apac", WD + "ncr.wd1/ext_intern_apac"], added=CAMPUS),
    C("nagarro", "Nagarro", "software", "Gurugram, Noida", ["smartrecruiters:Nagarro1"], added=CAMPUS),
    C("amdocs", "Amdocs", "software", "Gurugram, Pune", ["eightfold:amdocs.com"], added=CAMPUS),
    C("bloomreach", "Bloomreach", "software", "Bengaluru", ["greenhouse:bloomreach"], added=CAMPUS),
    C("celigo", "Celigo", "software", "Hyderabad", ["greenhouse:celigo"], added=CAMPUS),
    C("teikametrics", "Teikametrics", "software", "Bengaluru", ["greenhouse:teikametrics"], added=CAMPUS),
    C("paloalto", "Palo Alto Networks", "software", "Bengaluru", portal="https://jobs.paloaltonetworks.com/en", note=NO_READER, added=CAMPUS),
    C("intuit", "Intuit", "software", "Bengaluru", portal="https://jobs.intuit.com/", note=OPTED_OUT, added=CAMPUS),
    C("mathworks", "MathWorks", "software", "Bengaluru, Hyderabad", portal="https://www.mathworks.com/company/jobs/opportunities/", note=NO_READER, added=CAMPUS),
    # ------------------------------------------------------------ AI & data science
    C("openai", "OpenAI", "ai", "New Delhi", ["ashby:openai"]),
    C("anthropic", "Anthropic", "ai", "Bengaluru", ["greenhouse:anthropic"]),
    C("fractal", "Fractal Analytics", "ai", "Gurugram, Mumbai, Bengaluru", [WD + "fractal.wd1/Careers"]),
    C("quantiphi", "Quantiphi", "ai", "Mumbai, Bengaluru", [WD + "quantiphi.wd1/Careers_at_Quantiphi"]),
    C("sigmoid", "Sigmoid", "ai", "Bengaluru", ["greenhouse:sigmoid"]),
    C("sarvam", "Sarvam AI", "ai", "Bengaluru", ["auto:sarvam"]),
    C("truefoundry", "TrueFoundry", "ai", "Bengaluru", ["greenhouse:truefoundry"], added="2026-12-21"),
    C("krutrim", "Krutrim", "ai", "Bengaluru", ["auto:krutrim"]),
    C("tigeranalytics", "Tiger Analytics", "ai", "Chennai, Bengaluru", ["auto:tigeranalytics"]),
    C("tredence", "Tredence", "ai", "Bengaluru, Gurugram", ["auto:tredence"]),
    C("qure", "Qure.ai", "ai", "Mumbai", ["auto:qureai"]),
    C("exl", "EXL", "ai", "Noida, Gurugram", ["oracle:fa-ewjt-saasfaprod1.fa.ocs.oraclecloud.com/CX_2"], added="2026-12-21"),
    C("zs", "ZS", "ai", "Gurugram, Pune, Bengaluru", portal="https://jobs.zs.com/"),
    C("koreai", "Kore.ai", "ai", "Hyderabad", ["smartrecruiters:KoreAi"], added=CAMPUS),
    C("blend", "Blend", "ai", "Hyderabad", ["smartrecruiters:Blend360"], added=CAMPUS),
    C("skitai", "Skit.ai", "ai", "Bengaluru", ["smartrecruiters:vernacularai"], added=CAMPUS),
    C("axtria", "Axtria", "ai", "Noida, Gurugram", portal="https://axtria.com/careers/", note=NO_READER, added=CAMPUS),
    # ------------------------------------------------------------ quant & trading (not selected by default)
    C("towerresearch", "Tower Research Capital", "quant", "Gurugram", ["greenhouse:towerresearchcapital"], default=False),
    C("worldquant", "WorldQuant", "quant", "Mumbai, Gurugram", ["greenhouse:worldquant"], default=False),
    C("imc", "IMC Trading", "quant", "Mumbai", ["greenhouse:imc"], default=False),
    C("jumptrading", "Jump Trading", "quant", "Gurugram", ["greenhouse:jumptrading"], default=False),
    C("graviton", "Graviton Research Capital", "quant", "Gurugram", ["auto:gravitonresearchcapital"], default=False),
    C("quadeye", "Quadeye", "quant", "Gurugram", ["auto:quadeye"], default=False),
    C("alphagrep", "AlphaGrep", "quant", "Gurugram, Mumbai", ["auto:alphagrep"], default=False),
    C("deshaw", "D. E. Shaw India", "quant", "Hyderabad, Bengaluru, Gurugram", ["site:deshaw"], default=False,
      added="2026-12-21"),
]


def portal_of(c: Company) -> str:
    """Where to look at a company's openings yourself: its portal, its job board, or failing that a web search."""
    from .sources import careers_page

    if c.portal:
        return c.portal
    for token in c.sources:
        if url := careers_page(token):
            return url
    return "https://www.google.com/search?" + urlencode({"q": f"{c.name} careers India"})


# Employers found on public board lists (see catalog_boards.py): read like the rest, but ticked by you, not by default.
CATALOG += [C(i, n, "more", "India", [tok], default=False) for i, n, tok in BOARDS]
# YC startups hiring in India (see catalog_yc.py). Those without a known board link to their website meanwhile.
CATALOG += [C(i, n, "yc", hubs, [tok], portal=site if tok.startswith("auto:") else None, default=False,
              note=f"Y Combinator, {batch}.") for i, n, hubs, tok, site, batch in YC]

# A company the app can't read has no job feed to check; it is looked for on Google for Jobs (fetching.out_of_reach) and through
# your job-alert emails, so it sits in its own group instead of among the ones that are read.
CATALOG = [replace(c, group="alerts") if not c.sources else c for c in CATALOG]
BY_ID = {c.id: c for c in CATALOG}
BY_TOKEN: dict[str, Company] = {t: c for c in CATALOG for t in c.sources}
DEFAULT_IDS = [c.id for c in CATALOG if c.default and c.sources]
GROUP_NAMES = dict(GROUPS)

assert len(BY_ID) == len(CATALOG), "duplicate company id in catalog"
assert all(c.group in GROUP_NAMES for c in CATALOG), "unknown catalog group"
