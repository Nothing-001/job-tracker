"""Y Combinator startups hiring in India, for the "Y Combinator startups" group (none ticked by default).

Work at a Startup (YC's job site) forbids scraping and has no public API, so the app reads these companies' own
boards instead. The names come from the open yc-oss dataset (github.com/yc-oss/api, companies marked hiring, with
India among their locations), checked on 20 Dec 2026. Four have a board the app found and checked by hand (its company
and Indian locations match). The rest had no board on the platforms the app reads that day; they are looked up again
(auto:) weekly while ticked, and otherwise link to the company's website. Left out: companies whose name found another
company's board (Apollo, Rivia, IMT), and ones with names too common to look up safely (Infinity, Infer, Weekday). YC companies already in the catalog (Razorpay, Meesho, Cashfree, Groww, FamPay) stay in their
own groups.

Each row is (id, name, hubs, source token, website, YC batch).
"""

YC: list[tuple[str, str, str, str, str | None, str]] = [
    ('yc-adalat-ai', 'Adalat AI', 'Bengaluru', 'auto:adalat-ai', 'https://adalat.ai/', 'Fall 2026'),
    ('yc-algouniversity', 'AlgoUniversity', 'Bengaluru', 'auto:algouniversity', 'http://algouniversity.com/', 'Summer 2021'),
    ('yc-betterhalf', 'Betterhalf', 'Bengaluru', 'auto:betterhalf', 'https://betterhalf.ai', 'Winter 2021'),
    ('yc-binks', 'Binks', 'Bengaluru', 'auto:binks', 'https://getbinks.com/', 'Summer 2019'),
    ('yc-bolna-ai', 'Bolna AI', 'Bengaluru', 'ashby:bolna', 'https://bolna.ai', 'Fall 2025'),
    ('yc-businessonbot', 'BusinessOnBot', 'Bengaluru', 'auto:businessonbot', 'https://www.businessonbot.com/', 'Winter 2021'),
    ('yc-cardboard', 'Cardboard', 'Bengaluru', 'ashby:cardboard', 'https://cardboard.ai', 'Winter 2026'),
    ('yc-cityfurnish', 'Cityfurnish', 'New Delhi', 'auto:cityfurnish', 'https://cityfurnish.com/', 'Winter 2019'),
    ('yc-clickpe', 'ClickPe', 'Surat', 'auto:clickpe', 'https://clickpe.ai/', 'Winter 2023'),
    ('yc-clinikally', 'Clinikally', 'Gurugram', 'auto:clinikally', 'https://www.clinikally.com/', 'Summer 2022'),
    ('yc-codingal', 'Codingal', 'Bengaluru', 'auto:codingal', 'https://www.codingal.com/?utm_source=yc', 'Winter 2021'),
    ('yc-coulomb-ai', 'Coulomb AI', 'Bengaluru', 'auto:coulomb-ai', 'https://coulomb.ai/', 'Summer 2021'),
    ('yc-drip-capital', 'Drip Capital', 'Maharashtra', 'auto:drip-capital', 'http://dripcapital.com', 'Summer 2015'),
    ('yc-enerjazz', 'Enerjazz', 'Delhi', 'auto:enerjazz', 'https://www.enerjazz.tech/', 'Summer 2021'),
    ('yc-explorex', 'Explorex', 'Bengaluru', 'auto:explorex', 'https://explorex.co', 'Summer 2020'),
    ('yc-gosats', 'GoSats', 'Bengaluru', 'auto:gosats', 'https://gosats.io', 'Winter 2022'),
    ('yc-helloverify', 'Helloverify', 'Noida', 'auto:helloverify', 'https://www.helloverify.ae', 'Winter 2018'),
    ('yc-inito', 'Inito', 'Bengaluru', 'auto:inito', 'https://www.inito.com/', 'Winter 2019'),
    ('yc-kalam-labs', 'Kalam Labs', 'India', 'auto:kalam-labs', 'http://www.kalamlabs.in', 'Summer 2021'),
    ('yc-kodo', 'Kodo', 'Mumbai, Hyderabad', 'smartrecruiters:kodo', 'https://www.kodo.com', 'Winter 2021'),
    ('yc-landeed', 'Landeed', 'Hyderabad', 'auto:landeed', 'https://www.landeed.com/', 'Summer 2022'),
    ('yc-leena-ai', 'Leena AI', 'New Delhi', 'workable:leena-ai', 'https://www.leena.ai', 'Summer 2018'),
    ('yc-material-depot', 'Material Depot', 'Bengaluru', 'auto:material-depot', 'https://materialdepot.com', 'Winter 2022'),
    ('yc-morphle-labs', 'Morphle Labs', 'Bengaluru', 'auto:morphle-labs', 'https://morphlelabs.com', 'Winter 2020'),
    ('yc-neodocs', 'Neodocs', 'Maharashtra', 'auto:neodocs', 'https://www.neodocs.in', 'Summer 2021'),
    ('yc-onefin', 'OneFin', 'Bengaluru', 'auto:onefin', 'https://www.onefin.in', 'Winter 2017'),
    ('yc-optifye-ai', 'Optifye.ai', 'New Delhi', 'auto:optifye-ai', 'https://www.optifye.ai', 'Winter 2025'),
    ('yc-primevault', 'PrimeVault', 'Bengaluru', 'auto:primevault', 'https://www.primevault.com', 'Summer 2022'),
    ('yc-ramain', 'RamAIn', 'Bengaluru', 'auto:ramain', 'https://ramain.ai', 'Winter 2026'),
    ('yc-rocketsdr', 'RocketSDR', 'Bengaluru', 'auto:rocketsdr', 'https://rocketsdr.ai', 'Winter 2021'),
    ('yc-shortloop', 'ShortLoop', 'Bengaluru', 'auto:shortloop', 'https://shortloop.dev/', 'Winter 2023'),
    ('yc-superkalam', 'SuperKalam', 'Bengaluru', 'auto:superkalam', 'https://superkalam.com', 'Winter 2023'),
    ('yc-surebright', 'SureBright', 'New Delhi', 'auto:surebright', 'https://surebright.com/', 'Summer 2024'),
    ('yc-swadesh', 'Swadesh', 'New Delhi', 'auto:swadesh', 'http://www.swadesh.co', 'Summer 2019'),
    ('yc-vahan', 'Vahan', 'Bengaluru', 'auto:vahan', 'https://vahan.ai', 'Summer 2019'),
    ('yc-wifi-dabba-inc', 'Wifi Dabba', 'Bengaluru', 'auto:wifi-dabba-inc', 'https://dabba.com', 'Winter 2017'),
    ('yc-xpay', 'xPay', 'Bengaluru', 'auto:xpay', 'https://www.xpaycheckout.com/', 'Winter 2024'),
    ('yc-ziffyhomes', 'ZiffyHomes', 'Gurugram', 'auto:ziffyhomes', 'https://www.ziffyhomes.com/', 'Summer 2018'),
    ('yc-zuddl', 'Zuddl', 'Telangana', 'auto:zuddl', 'http://www.zuddl.com', 'Summer 2020'),
]
