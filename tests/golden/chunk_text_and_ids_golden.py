"""Golden lock for reader text hashes and stable chunk ids."""

from __future__ import annotations

# pragma: allowlist secret
GOLDEN: dict[str, dict[str, object]] = {
    'Bank_Statement_Sep2026.csv': {
        'fixture': 'tests/fixtures/documents/csv__company-a__2025-FY__q4-ledger.csv',
        'kind': 'csv',
        'reader_text_sha256': '4b3633ad3518010ed15e775a3e3faccdee9d53995fa5f6d48adb8e2e7d17cec1',  # pragma: allowlist secret
        'chunk_count': 2,
        'chunk_text_sha256': '09d6ba03fa9146c00a4c7db38c6dabdad84d3d96b29786fd1503e4b69ab3a46a',  # pragma: allowlist secret
        'chunk_ids': [
            'ed37ea2eb85d93c3b762909edaf67dbe9a6a9c027a0687393e61888eb354e354',  # pragma: allowlist secret
            'cb7d84d58e4d77c88f0e5b0beb13fb8e336c63542ff79958454520a77bf50d90',  # pragma: allowlist secret
        ],
        'chunk_content_hashes': [
            'ab9f4c6f10d57f5a4605fef7a3316cf9f24b8939861f43b6b9ac2ed9409ce129',  # pragma: allowlist secret
            'f838012b207159ae2f0c61c0bbad91b58ffa44d19bea57bc0dd70cfb341525fa',  # pragma: allowlist secret
        ],
    },
    'Budget_vs_Actual_FY2026.xlsx': {
        'fixture': 'tests/fixtures/documents/xlsx__company-a__2025-FY__budget-vs-actual.xlsx',
        'kind': 'xlsx',
        'reader_text_sha256': 'e468b4e363485cf7b51574f0afe194250c893cd62a0c39533ee16812b23492bb',  # pragma: allowlist secret
        'chunk_count': 1,
        'chunk_text_sha256': 'e468b4e363485cf7b51574f0afe194250c893cd62a0c39533ee16812b23492bb',  # pragma: allowlist secret
        'chunk_ids': [
            '4ae4f6d2a7417ed94f20047b1b7221ef649fcce039b9639138382d12ab518003',  # pragma: allowlist secret
        ],
        'chunk_content_hashes': [
            '7d5ea47023b32df53300805ee31057476268f48d87918eb0c88152528de180b6',  # pragma: allowlist secret
        ],
    },
    'Income_Statement_FY2026.pdf': {
        'fixture': 'tests/fixtures/documents/pdf__company-a__2025-FY__annual-report.pdf',
        'kind': 'pdf',
        'reader_text_sha256': 'eaecd03ca11c839d26b39f809493c5ad3d4f0fcdd2e656a6416f2b6cdcdcfc08',  # pragma: allowlist secret
        'chunk_count': 9,
        'chunk_text_sha256': 'eaecd03ca11c839d26b39f809493c5ad3d4f0fcdd2e656a6416f2b6cdcdcfc08',  # pragma: allowlist secret
        'chunk_ids': [
            'b6fadec4e06251c85fd7c78d7ca1e04a09e5d499ef35d6321a8769294e9b89fb',  # pragma: allowlist secret
            'ee8fbd1d0205b2edd4366f8e574152c91118ac06ac5ac5416a2f36ca37c2ede2',  # pragma: allowlist secret
            '131bc2d70e518679b254d35c5d4a079b4f78764fbf682a374fe216accb03f0df',  # pragma: allowlist secret
            '30f5d6f78bc584fceb8d637c08b3bed9b7a3e1204252177f2b191b6560f886b6',  # pragma: allowlist secret
            'c0e9ac83f88fa5a781bcf9304fbf178bb884b443fe24e5e9ea1dfaffb91e9fb3',  # pragma: allowlist secret
            '15a73b8f9abf75d764f406417d65d8b9b26baf66e7518ea821c129d0e3c237d9',  # pragma: allowlist secret
            '9ac64f274b95f51327ab92efad74057fa6cccbb93696c2a685e9b72bdd84ede8',  # pragma: allowlist secret
            '76155cdc6f14bba359c79e8673ee144beb7bd92558c1c9f134876170b1631119',  # pragma: allowlist secret
            'cd08e2c67bea763712b7b681dc3a86d36c550a3f0ff5fb5add43fb440a26c98b',  # pragma: allowlist secret
        ],
        'chunk_content_hashes': [
            'd3601f554283382853186c14120f15801fa6e45dd7997d1285d623af15435395',  # pragma: allowlist secret
            'c8e26eb7df3b9f6a0361df0f448060d6cb853c8db462f8ef2cf76b99ae0a69b6',  # pragma: allowlist secret
            '760868c9f471a153f3bd9f4f35e61952de9b62d87353eff8edace417465a470b',  # pragma: allowlist secret
            '0dc871270fe8713a3dac2858bf47959a0510d8e6f09625997c4d906117b522e9',  # pragma: allowlist secret
            '9ce41774c8bc7a1ed5ce40e182c62900594106e1a56e68da44e1a9e83fd2bc8d',  # pragma: allowlist secret
            'ac9b7f1313d3ce45e9eb749563fdceea1068e40295322562d35e933aa3a142db',  # pragma: allowlist secret
            '76752e11b590ac62acdb2b57e34c4d911ca2b5bad3b9017419f7183df1814277',  # pragma: allowlist secret
            'e90f46bab8241bc00840866ecf2e4faece538c2b7c84d00914b8cfe280f6c5d6',  # pragma: allowlist secret
            '0395981173f756f4d38c3706ee69fca8d197b44ae9ce7a1ce013a24f17f00097',  # pragma: allowlist secret
        ],
    },
    'Invoice_Scanned.pdf': {
        'fixture': 'tests/fixtures/documents/scan__company-a__2026-Q3__bank-statement.pdf',
        'kind': 'pdf_scan',
        'reader_text_sha256': '75a11da44c802486bc6f65640aa48a730f0f684c5c07a42ba3cd1735eb3fb070',  # pragma: allowlist secret
        'chunk_count': 0,
        'chunk_text_sha256': 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855',  # pragma: allowlist secret
        'chunk_ids': [],
        'chunk_content_hashes': [],
    },
    'Supply_Contract.docx': {
        'fixture': 'tests/fixtures/documents/docx__company-a__2025-FY__board-notes.docx',
        'kind': 'docx',
        'reader_text_sha256': 'e7d7a67df76db8bf2cca9761c228923f1e14b4d380501b2069efa17bca136704',  # pragma: allowlist secret
        'chunk_count': 1,
        'chunk_text_sha256': 'e7d7a67df76db8bf2cca9761c228923f1e14b4d380501b2069efa17bca136704',  # pragma: allowlist secret
        'chunk_ids': [
            '2259dc2303f3c5b671f11048e552168e694476d5c215cbcbc88002e0eba15e90',  # pragma: allowlist secret
        ],
        'chunk_content_hashes': [
            'bb674762387284f11b2c928b41f05b72a7b95a826900c3998e2e29cfa1aec60e',  # pragma: allowlist secret
        ],
    },
}
