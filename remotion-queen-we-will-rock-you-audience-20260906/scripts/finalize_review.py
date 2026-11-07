"""Create a handoff receipt after the actual delivery contact sheet has been inspected."""
import hashlib,json,sys
from datetime import datetime,timezone
from pathlib import Path
root=Path(__file__).resolve().parents[1]
assert '--visual-reviewed' in sys.argv,'Do not sign off without inspecting the actual exported frames.'
qa=json.loads((root/'review/technical-qa.json').read_text())
video=Path(qa['file'])
with video.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
assert digest==qa['sha256'],'Delivery changed after technical checks.'
for file in ['final-contact-sheet.jpg','opening-inspection.jpg','middle-frame.jpg','final-frame.jpg','handoff-final-inspection.jpg']:
    assert (root/'review'/file).exists()
qa['style']['contactSheetReviewed']=True
qa['status']='READY_FOR_USER_REVIEW'
qa['visualReview']={
    'method':'Inspected rendered contact sheet, first-three-second frame sampling without audio, full-size interview/final frames, and replacement stage-shot frames.',
    'observations':['Full-bleed portrait footage, no title/CTA/end cards.','Brian remains visible during original speech; captions stay below his face.','Replaced a fast camera pan with a stable Freddie stage shot and corrected its subject crop.','Original concert picture and soundtrack remain continuous through the 12.8-second finale.','Normal source softness remains; no claim of native-HD concert footage.'],
    'humanListeningPerformed':False,
    'reviewedAtUtc':datetime.now(timezone.utc).isoformat()
}
(root/'review/technical-qa.json').write_text(json.dumps(qa,indent=2)+'\n')
receipt={k:qa[k] for k in ['status','file','sha256','bytes','durationSeconds','dimensions','publication','limitations']}
receipt.update(title='Queen Turned the Audience Into the Band',thumbnail=str(root/'review/cover-frame.jpg'),qaReport=str(root/'review/technical-qa.json'),sourceMap=str(root/'research/script-to-footage-map.json'),renderRuntime='Remotion 4.0.356',socialAccountMutationsPerformed=False)
(root/'output/delivery-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
print(json.dumps(receipt,indent=2))
