"""Render a browser-side, image-specific road-safety review."""
import base64
import json


def image_review_html(context, image_bytes=None, content_type="image/jpeg"):
    """Scan a selected KartaView photo locally, using cached bytes or its CDN URL."""
    if image_bytes:
        context = dict(context)
        context["imageData"] = base64.b64encode(image_bytes).decode("ascii")
        context["imageType"] = content_type if content_type.startswith("image/") else "image/jpeg"
    context_data = base64.b64encode(json.dumps(context, ensure_ascii=False).encode("utf-8")).decode("ascii")
    template = r"""<!doctype html>
<html><head><meta name="viewport" content="width=device-width, initial-scale=1">
<style>
* { box-sizing: border-box; }
body { margin: 0; padding: 12px; background: #0b1220; color: #e8f0f2; font: 14px/1.55 system-ui, sans-serif; }
img { display:block; width:100%; max-height:460px; object-fit:contain; border-radius:12px; background:#131e2b; }
.panel { margin-top:12px; padding:16px; border:1px solid #2d4351; border-radius:14px; background:#132330; }
h2 { margin:0 0 5px; color:#8ae2c7; font-size:1.15rem; }
h3 { margin:20px 0 7px; color:#8ae2c7; font-size:1rem; }
p { margin:5px 0; }
.kicker { color:#aebdc8; font-size:.88rem; }
.cause { margin:10px 0; padding:10px 12px; border-left:3px solid #65c9ad; background:#192d39; border-radius:6px; }
.muted { color:#aebdc8; font-size:.88rem; }
</style></head><body>
<img id="street-photo" alt="" aria-hidden="true" style="display:none">
<main class="panel" aria-live="polite">
  <h2>Hotspot street-safety review</h2>
  <p id="hotspot-line" class="kicker"></p>
  <p id="record-snapshot"></p>
  <p id="analysis-status" class="muted">Preparing the photo and crash-record review…</p>
  <div id="report"></div>
</main>
<script src="https://cdn.jsdelivr.net/npm/@tensorflow/tfjs@4.22.0/dist/tf.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/@tensorflow-models/coco-ssd@2.2.3/dist/coco-ssd.min.js"></script>
<script>
(async function() {
  const image = document.getElementById('street-photo');
  const status = document.getElementById('analysis-status');
  const report = document.getElementById('report');
  const bytes = Uint8Array.from(atob('__CONTEXT__'), c => c.charCodeAt(0));
  const context = JSON.parse(new TextDecoder().decode(bytes));
  document.getElementById('hotspot-line').textContent = `HOTSPOT: ${context.road}  |  FOCUS: ${context.focus}`;
  document.getElementById('record-snapshot').textContent = context.snapshot;

  const loadScript = (urls) => new Promise((resolve, reject) => {
    let index = 0;
    const next = () => {
      if (index >= urls.length) return reject(new Error('Vision library unavailable'));
      const script = document.createElement('script');
      script.src = urls[index++];
      script.onload = resolve;
      script.onerror = next;
      document.head.appendChild(script);
    };
    next();
  });
  const loadKartaPhoto = async () => {
    if (context.imageData) {
      image.src = `data:${context.imageType || 'image/jpeg'};base64,${context.imageData}`;
      await image.decode();
      if (image.naturalWidth > 0) return image;
    }
    const urls = Array.isArray(context.imageUrls) ? context.imageUrls : [];
    let lastError;
    for (const url of urls.slice(0, 5)) {
      try {
        await new Promise((resolve, reject) => {
          const timeout = setTimeout(() => reject(new Error('Photo request timed out')), 10000);
          image.crossOrigin = 'anonymous';
          image.onload = () => { clearTimeout(timeout); resolve(); };
          image.onerror = () => { clearTimeout(timeout); reject(new Error('Photo request failed')); };
          image.src = url;
        });
        await image.decode();
        if (image.naturalWidth > 0) return image;
      } catch (error) { lastError = error; }
    }
    throw lastError || new Error('No KartaView image URL was available');
  };
  const safeCaption = (value) => String(value || '').replace(/[<>]/g, '').trim();
  const containsAny = (text, words) => words.some(word => text.includes(word));
  const listItems = (values) => values && values.length ? values.join(', ') : 'not available in these crash records';
  const section = (title, body) => {
    const heading = document.createElement('h3');
    heading.textContent = title;
    report.appendChild(heading);
    if (Array.isArray(body)) {
      for (const item of body) {
        const paragraph = document.createElement('p');
        paragraph.textContent = item;
        report.appendChild(paragraph);
      }
    } else {
      const paragraph = document.createElement('p');
      paragraph.textContent = body;
      report.appendChild(paragraph);
    }
  };
  const cause = (rank, title, seen, matters, backed, confidence) => {
    const box = document.createElement('div');
    box.className = 'cause';
    const heading = document.createElement('strong');
    heading.textContent = `Cause ${rank}: ${title}`;
    box.appendChild(heading);
    for (const line of [`Seen in photo: ${seen}`, `Why it matters: ${matters}`, `Backed by records: ${backed}`, `Confidence: ${confidence}`]) {
      const paragraph = document.createElement('p');
      paragraph.textContent = line;
      box.appendChild(paragraph);
    }
    report.appendChild(box);
  };

  let detections = [];
  let photoReady = false;
  try {
    status.textContent = 'Opening this photo directly from KartaView for an on-device scan…';
    await loadKartaPhoto();
    photoReady = true;
    if (!window.tf) await loadScript([
      'https://cdn.jsdelivr.net/npm/@tensorflow/tfjs@4.22.0/dist/tf.min.js',
      'https://unpkg.com/@tensorflow/tfjs@4.22.0/dist/tf.min.js'
    ]);
    if (!window.cocoSsd) await loadScript([
      'https://cdn.jsdelivr.net/npm/@tensorflow-models/coco-ssd@2.2.3/dist/coco-ssd.min.js',
      'https://unpkg.com/@tensorflow-models/coco-ssd@2.2.3/dist/coco-ssd.min.js'
    ]);
    await tf.ready();
    const detector = await cocoSsd.load({base: 'lite_mobilenet_v2'});
    detections = await detector.detect(image, 40, 0.4);
  } catch (error) {
    // Keep the six-part record-backed review visible even when this photo
    // cannot be opened for scanning or the detector is unavailable.
  }

  let caption = '';
  const counts = {};
  const zones = {};
  const accepted = ['person', 'bicycle', 'car', 'motorcycle', 'bus', 'truck', 'traffic light', 'stop sign'];
  for (const item of detections.filter(value => accepted.includes(value.class))) {
    counts[item.class] = (counts[item.class] || 0) + 1;
    const middle = (item.bbox[0] + item.bbox[2] / 2) / image.naturalWidth;
    const side = middle < .34 ? 'left' : middle > .66 ? 'right' : 'center';
    zones[item.class] = zones[item.class] || new Set();
    zones[item.class].add(side);
  }
  const plural = {person:'people', bicycle:'bicycles', car:'cars', motorcycle:'motorcycles', bus:'buses', truck:'trucks', 'traffic light':'traffic lights', 'stop sign':'stop signs'};
  const visible = Object.entries(counts).map(([name, count]) => `${count} ${count === 1 ? name : plural[name]} (${[...zones[name]].join(' and ')})`);
  const scene = caption.toLowerCase();
  const vehicleCount = ['car','motorcycle','bus','truck'].reduce((sum, name) => sum + (counts[name] || 0), 0);
  const pedestrianCount = counts.person || 0;
  const controls = ['traffic light','stop sign'].filter(name => counts[name]).map(name => plural[name]);
  const layoutDetail = !photoReady ? 'The selected KartaView photo could not be opened for scanning; layout is not assessed.'
    : containsAny(scene, ['intersection','junction','roundabout','crossroad','curve','bend','bridge','ramp'])
    ? caption : (caption || (visible.length ? `The scan detected ${visible.join(', ')}; road layout details are not clear.` : 'Junction type, lane count, median, bends, and slope are not clear from this photo scan.'));
  const surfaceDetail = !photoReady ? 'The photo could not be scanned; surface condition is not assessed.'
    : containsAny(scene, ['wet','pothole','gravel','mud','damaged','rough','pavement','road surface'])
    ? caption : 'Surface condition, potholes, loose material, and lane-marking wear cannot be confirmed by this scan.';
  const markingDetail = !photoReady ? 'The photo could not be scanned; markings and signs are not assessed.'
    : containsAny(scene, ['crosswalk','crossing','lane marking','road sign','stop sign','traffic light']) || controls.length
    ? `${controls.length ? `Detected: ${controls.join(', ')}. ` : ''}${caption || ''}`
    : 'A missing or faded crossing, warning sign, or speed limit cannot be confirmed from this view.';
  const lightingDetail = !photoReady ? 'The photo could not be scanned; lighting and visibility are not assessed.'
    : containsAny(scene, ['night','dark','shadow','glare','streetlight','street light'])
    ? caption : 'Lighting, glare, and blocked sightlines are not reliably measurable from one photo.';
  const trafficDetail = !photoReady ? 'The photo could not be scanned; people and traffic are not assessed.'
    : visible.length ? visible.join(', ') : 'No supported road users were clearly detected.';
  const safetyDetail = !photoReady ? 'The photo could not be scanned; safety features are not assessed.'
    : controls.length ? `Visible traffic controls detected: ${controls.join(', ')}.` : 'No signal, footbridge, barrier, or speed breaker was confidently identified; absence is not confirmed.';

  section('1. WHAT THE PICTURE SHOWS', [
    `Layout: ${layoutDetail}`,
    `Surface: ${surfaceDetail}`,
    `Markings & signs: ${markingDetail}`,
    `Lighting & visibility: ${lightingDetail}`,
    `People & traffic: ${trafficDetail}${caption ? ` Scene description: ${caption}` : ''}`,
    `Safety features: ${safetyDetail}`
  ]);

  section('2. WHY ACCIDENTS LIKELY HAPPEN HERE (ranked)',
    'Possible explanations connect visible details with recorded crash patterns; they are not proven causes.');
  const topPattern = context.patterns[0] || 'crash type not recorded';
  const isNight = Boolean(context.lighting && /dark|night|dusk|dawn/i.test(context.lighting));
  const hasWeather = Boolean(context.weather && /rain|snow|fog|storm|wet|ice|sleet|hail/i.test(context.weather));
  const hasPeople = photoReady && (pedestrianCount > 0 || /pedestrian|crosswalk|crossing|person|people/i.test(scene));
  const hasVehicles = photoReady && (vehicleCount > 0 || /car|truck|bus|motorcycle|vehicle|traffic/i.test(scene));
  const focus = context.focus;
  if (focus === 'Pedestrian Risk') {
    cause(1, 'Conflict between people crossing or walking and moving traffic',
      hasPeople ? `People or a pedestrian-related scene were detected/described${hasVehicles ? ' alongside traffic' : ''}.` : 'A pedestrian conflict is not clearly visible in this selected view.',
      'A person can be exposed to a moving vehicle when crossing paths or walking beside traffic without a protected space.',
      context.patternEvidence || 'Partly; pedestrian-specific details are not available.',
      hasPeople && context.patternEvidence ? 'Medium' : 'Low');
    cause(2, isNight ? 'Reduced visibility during darker periods' : 'Crossing and turning paths may meet at this location',
      isNight ? `Crash records most often show ${context.lighting}.` : 'The image cannot establish traffic movement or a driver’s view at the time of a crash.',
      'People may be harder to see or vehicles may cross a walking route; the records do not establish which happened.',
      isNight ? `Partly; ${context.lighting} is the most common recorded lighting.` : 'Not checked in the available fields.',
      isNight ? 'Low' : 'Low');
  } else if (focus === 'Single-Vehicle / Skid') {
    cause(1, 'Loss of control or leaving the road',
      containsAny(scene, ['curve','bend','wet','gravel','pothole']) ? caption : 'A single still photo cannot show speed, braking, or the vehicle path before impact.',
      'A vehicle can leave its path when grip, speed, or steering control is unsuitable for the road conditions.',
      context.patternEvidence || `The leading recorded category is ${topPattern}.`,
      context.patternEvidence ? 'Medium' : 'Low');
    cause(2, hasWeather || isNight ? 'Weather or visibility conditions may have reduced control or sight distance' : 'Road condition or visibility may have contributed',
      hasWeather || isNight ? [context.weather, context.lighting].filter(Boolean).join('; ') : 'Road surface and crash-time visibility are not established by this image.',
      'Wet or low-visibility conditions can reduce grip and reaction time, but this needs confirmation against the actual incident records.',
      hasWeather || isNight ? `Partly; ${[context.weather, context.lighting].filter(Boolean).join(' / ')} are the most common recorded conditions.` : 'Not checked in the available fields.',
      'Low');
  } else if (focus === 'Multi-Vehicle Crash') {
    cause(1, 'Vehicles crossing, turning, merging, or following too closely',
      hasVehicles ? `${vehicleCount || 'Vehicles'} vehicle(s) appear in this view${caption ? `; ${caption}` : ''}.` : 'Vehicle movement and spacing at crash time are not visible in this still image.',
      'Different paths or short following distances can create a collision when traffic converges or slows.',
      context.patternEvidence || `The leading recorded category is ${topPattern}.`,
      context.patternEvidence ? 'Medium' : 'Low');
    cause(2, isNight || hasWeather ? 'Visibility or road conditions may have affected reaction time' : 'Traffic-control or sightline conflict may have affected decisions',
      isNight || hasWeather ? [context.weather, context.lighting].filter(Boolean).join('; ') : 'The photo cannot establish signal timing, approach speed, or sight distance at the time.',
      'A driver may have less time to notice a stopping or crossing vehicle; the records do not prove this occurred.',
      isNight || hasWeather ? `Partly; ${[context.weather, context.lighting].filter(Boolean).join(' / ')} are common recorded conditions.` : 'Not checked in the available fields.',
      'Low');
  } else {
    cause(1, `Recorded crash pattern: ${topPattern}`,
      caption || (visible.length ? `Detected ${visible.join(', ')}.` : 'The image scan could not identify a specific contributing feature.'),
      'This pattern may involve a conflict between road users, but the category alone does not prove the cause.',
      context.patternEvidence || 'Partly; this category is the most common recorded pattern in the selected zone.',
      context.patternEvidence ? 'Medium' : 'Low');
    cause(2, 'A location-specific movement or visibility conflict',
      'The still image does not show the full approach, traffic flow, or crash moment.',
      'A field review can check whether turning, crossing, stopping, or limited sight distance matches the recorded pattern.',
      'Not checked in the available fields.', 'Low');
  }

  section('3. WHO IS MOST AT RISK', focus === 'Pedestrian Risk'
    ? 'Pedestrians first; also motorcyclists and drivers where their paths cross.'
    : focus === 'Single-Vehicle / Skid'
      ? 'People in the vehicle involved, nearby pedestrians, and motorcyclists sharing the road.'
      : focus === 'Multi-Vehicle Crash'
        ? 'Drivers and passengers, especially motorcyclists and rickshaw users sharing space with larger vehicles.'
        : 'People represented in the recorded crash pattern; pedestrians, riders, and vehicle occupants may all be affected.');

  const quickFix = focus === 'Pedestrian Risk' ? 'Check and refresh crossings; clear blocked walking routes; add temporary warning signs where a site inspection confirms the need.'
    : focus === 'Multi-Vehicle Crash' ? 'Check visibility and signs; clear sightline obstructions; use temporary speed or lane guidance during a site review.'
    : 'Inspect the location and address confirmed visibility or surface hazards; use temporary warning signs while repairs are assessed.';
  const mediumFix = focus === 'Pedestrian Risk' ? 'Consider protected crossing time, lighting, refuge space, and traffic calming after pedestrian counts and a design review.'
    : focus === 'Single-Vehicle / Skid' ? 'Review surface friction, drainage, curve warning, lighting, and speed management with a road engineer.'
    : 'Review signal timing, turning conflicts, approach speeds, lighting, and lane guidance using a traffic study.';
  const longFix = focus === 'Pedestrian Risk' ? 'Assess a redesigned junction, raised crossing, refuge island, or grade-separated crossing only where demand and access support it.'
    : 'Assess junction or corridor redesign, protected movements, and access changes using crash, traffic, and road-design studies.';
  section('4. SOLUTIONS', [
    `Quick fixes (days, low cost): ${quickFix}`,
    `Medium (weeks to months): ${mediumFix}`,
    `Longer-term (planning needed): ${longFix}`,
    'Who can act: local traffic police and city or highway authorities; property owners can help keep public sightlines clear.'
  ]);
  section('5. WORKAROUNDS FOR ROAD USERS', [
    'Drivers: slow down near the hotspot, keep space from the vehicle ahead, and expect people or turning traffic.',
    'Pedestrians: use a visible crossing where available, pause to check every direction, and avoid stepping out from behind parked vehicles.',
    'Riders: reduce speed, avoid blind-side positions beside large vehicles, and use lights or reflective clothing in low light.'
  ]);
  const capture = context.captured ? `The selected photo is dated ${context.captured}. ` : '';
  section('6. WHAT THE PHOTO CAN’T TELL US', [
    `${capture}It shows one angle and moment; it cannot establish crash-time traffic, speed, signal phase, surface grip, or whether a feature was present when incidents occurred.`,
    'Best next photo: take a daylight view from each approach, including the junction, road markings, signs, walking route, and sightline obstructions.',
    'Observations come from this photo and past records; causes are possible explanations, not proven.'
  ]);
  status.textContent = !photoReady
    ? 'This photo could not be opened for scanning. The record-based review is shown, and image observations are marked unavailable.'
    : visible.length
    ? 'Review generated from the selected KartaView photo and the crash records for this hotspot.'
    : 'The crash-record review is ready. The photo scanner could not identify clear visual details, so image-specific observations are marked as uncertain.';

  // Add a scene caption after the structured report is already on screen. This
  // avoids hiding the report while a first-use model download is in progress.
  (async function addSceneCaption() {
    try {
      if (!photoReady) return;
      status.textContent += ' Loading a more detailed photo description on this device…';
      let transformers;
      for (const url of [
        'https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.7.2',
        'https://esm.sh/@huggingface/transformers@3.7.2'
      ]) {
        try { transformers = await import(url); break; } catch (error) {}
      }
      if (!transformers) throw new Error('Scene model unavailable');
      const captioner = await transformers.pipeline('image-to-text', 'Xenova/vit-gpt2-image-captioning', {dtype: 'q8'});
      const result = await captioner(image);
      caption = safeCaption(result?.[0]?.generated_text || '');
      if (caption) {
        for (const heading of report.querySelectorAll('h3')) {
          if (heading.textContent.startsWith('1. WHAT')) {
            const details = [];
            let node = heading.nextElementSibling;
            while (node && node.tagName !== 'H3') {
              if (node.tagName === 'P') details.push(node);
              node = node.nextElementSibling;
            }
            if (details[0] && containsAny(caption.toLowerCase(), ['intersection','junction','roundabout','crossroad','curve','bend','bridge','ramp']))
              details[0].textContent = `Layout: the image caption describes ${caption}; exact lane count, median, and slope remain uncertain.`;
            if (details[1] && containsAny(caption.toLowerCase(), ['wet','pothole','gravel','mud','damaged','rough','pavement','road surface']))
              details[1].textContent = `Surface: the image caption mentions ${caption}; defects and grip cannot be measured from one image.`;
            if (details[2] && containsAny(caption.toLowerCase(), ['crosswalk','crossing','lane marking','road sign','stop sign','traffic light','signal']))
              details[2].textContent = `Markings & signs: the image caption mentions ${caption}; whether markings are faded or missing is not confirmed.`;
            if (details[3] && containsAny(caption.toLowerCase(), ['night','dark','shadow','glare','streetlight','street light']))
              details[3].textContent = `Lighting & visibility: the image caption mentions ${caption}; crash-time visibility may differ.`;
            if (details[4]) details[4].textContent += ` Scene caption: ${caption}`;
            if (details[5] && containsAny(caption.toLowerCase(), ['barrier','footbridge','speed bump','speed breaker','traffic signal','traffic light']))
              details[5].textContent = `Safety features: the image caption mentions ${caption}; confirm features during a site visit.`;
            break;
          }
        }
        const firstCauseObservation = report.querySelector('.cause p');
        if (firstCauseObservation) firstCauseObservation.textContent += ` Caption detail: ${caption}`;
        status.textContent = 'Complete: the review combines this KartaView photo with the hotspot crash records.';
      }
    } catch (error) {
      if (photoReady) status.textContent = 'The six-part review is ready. The detailed scene caption could not load; visible-object detections and crash records are shown above.';
    }
  })();
})();
</script></body></html>"""
    return template.replace("__CONTEXT__", context_data)
