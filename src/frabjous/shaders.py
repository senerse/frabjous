"""OpenGL 3.2 GLSL sources: sky/moon/weather, foreground weather layer and the ray-marched White Rabbit."""

GL_VERTEX_SHADER = b"""#version 150 core
in vec2 aPos;
in vec2 aUv;
uniform vec2 uViewSize;
uniform vec2 uPivot;
uniform float uCosA;
uniform float uSinA;
uniform int uRotate;
uniform vec4 uCropRect;
out vec2 vUv;
out vec2 vScreenUv;
out vec2 vSceneUv;
void main() {
    vec2 p = aPos;
    if (uRotate != 0) {
        vec2 rel = p - uPivot;
        p = vec2(rel.x * uCosA - rel.y * uSinA,
                 rel.x * uSinA + rel.y * uCosA) + uPivot;
    }
    vec2 suv = p / uViewSize;
    gl_Position = vec4(suv.x * 2.0 - 1.0, 1.0 - suv.y * 2.0, 0.0, 1.0);
    vUv = aUv;
    vScreenUv = suv;
    vSceneUv = uCropRect.xy + suv * uCropRect.zw;
}
"""

GL_FRAGMENT_SHADER = b"""#version 150 core
in vec2 vUv;
in vec2 vScreenUv;
in vec2 vSceneUv;
uniform sampler2D uTex;
uniform sampler2D uMask;
uniform int uUseMask;
uniform float uAlpha;
uniform vec3 uTint;
uniform vec4 uEdge;       // borders of a cut-out part inside its texture: the outermost pixel is softened
out vec4 fragColor;
void main() {
    vec4 c = texture(uTex, vUv);
    vec2 rim = min(vUv - uEdge.xy, uEdge.zw - vUv) / max(fwidth(vUv), vec2(1e-6));
    c.a *= clamp(min(rim.x, rim.y), 0.0, 1.0);
    if (uUseMask == 1) {
        c.a *= texture(uMask, vScreenUv).a;
    } else if (uUseMask == 2) {
        c.a *= texture(uMask, vSceneUv).r;
    }
    c.rgb *= uTint;
    c.a *= uAlpha;
    fragColor = vec4(c.rgb * c.a, c.a);
}
"""

_NOISE = """float hash21(vec2 p) {
    float a = fract(p.x * 0.7548777 + p.y * 0.5698403);
    float b = fract(p.x * 0.3819660 - p.y * 0.2360680 + 0.417);
    a = fract((a + 1.37) * (b + 2.71) * 71.93);
    b = fract((b + 3.19) * (a + 1.83) * 53.47);
    return fract((a + b * 1.618034) * 29.71 + a * b * 17.23);
}

vec2 hash22(vec2 p) {
    return vec2(hash21(p), hash21(p + 17.17));
}

float vnoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float a = hash21(i);
    float b = hash21(i + vec2(1.0, 0.0));
    float c = hash21(i + vec2(0.0, 1.0));
    float d = hash21(i + vec2(1.0, 1.0));
    return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    mat2 rot = mat2(0.8, 0.6, -0.6, 0.8);
    for (int i = 0; i < 5; i++) {
        v += a * vnoise(p);
        p = rot * p * 2.03 + vec2(13.1, 7.7);
        a *= 0.5;
    }
    return v;
}
"""

ATMOS_BG_FRAGMENT_SHADER = ("""#version 150 core
in vec2 vUv;
in vec2 vSceneUv;
uniform sampler2D uTex;
uniform sampler2D uSkyMask;
uniform sampler2D uSkyPlate;
uniform sampler2D uDayTex;
uniform float uTime;
uniform float uAspect;
uniform vec3 uSkyTop;
uniform vec3 uSkyMid;
uniform vec3 uSkyHorizon;
uniform float uSkyReplace;
uniform vec3 uFgTint;
uniform float uFgBright;
uniform vec2 uSunPos;
uniform float uSunIntensity;
uniform vec3 uSunColor;
uniform float uGodrayStrength;
uniform float uStarStrength;
uniform float uMoonKeep;
uniform float uMoonHaze;
uniform float uCandleStrength;
uniform float uCloudDensity;
uniform float uCloudDark;
uniform float uCloudPhase;
uniform vec3 uCloudBrightRgb;
uniform vec3 uCloudDarkRgb;
uniform float uMoonPhase;
uniform float uMoonIllum;
uniform float uMoonHemi;
uniform float uRainAmount;
uniform float uWetness;
uniform float uSnowCover;
uniform float uWind;
uniform float uCold;
uniform float uDaylight;
uniform float uSunny;
uniform float uStorm;
uniform float uLightningFlash;
uniform float uLightningSeed;
uniform float uChime;
uniform float uCrisp;     // 1: the screen is finer than the picture
uniform float uChimeAge;
uniform vec3 uRustle;
uniform vec2 uLids;       // eyelids (left, right guard)
uniform vec4 uGaze;       // gaze direction: xy left, zw right
uniform float uGazeW;
uniform sampler2D uRig;      // puppet parts: background | torso | upper arm | head + forearm
uniform sampler2D uRigDay;
uniform vec4 uPose[2];       // torso angle, head angle, jaw, active or not
uniform vec4 uArm[2];        // elbow xy, upper arm angle, forearm angle
uniform vec4 uJoint[2];      // rotated neck xy, rotated shoulder xy
out vec4 fragColor;

const vec2 MOON_C = vec2(0.6200, 0.2145);     // the trumpeter's parchment stops right in front of it (herald.py)
const float MOON_R = 0.068;

""" + _NOISE + """
// Over the painted eye: white + pupil when the gaze shifts, eyelid when blinking. Positions are 2560x1440 pixels.
vec3 guard_eye(vec3 col, vec2 px, vec2 c, vec2 ax, float ang, vec2 iris, float r,
               vec3 whiteA, vec3 whiteB, vec3 lidCol, vec2 gaze, float lid) {
    vec2 d = px - c;
    if (dot(d, d) > 520.0) {
        return col;
    }
    float ca = cos(ang);
    float sa = sin(ang);
    vec2 q = vec2(ca * d.x + sa * d.y, -sa * d.x + ca * d.y) / ax;
    float e = length(q);
    float soft = 0.9 / ax.y;
    if (uGazeW > 0.002) {
        vec2 ip = mix(iris, c + gaze * vec2(8.0, 5.0), uGazeW);
        vec3 eye = mix(whiteA, whiteB, clamp(q.x * 0.5 + 0.5, 0.0, 1.0));
        eye *= 0.55 + 0.45 * smoothstep(-1.0, -0.15, q.y);       // shadow of the upper eyelid
        eye *= 0.72 + 0.28 * smoothstep(1.0, 0.55, e);
        float id = length(px - ip);
        eye = mix(eye, vec3(0.055, 0.050, 0.060), smoothstep(r + 0.9, r - 0.9, id));
        eye += vec3(0.42, 0.44, 0.48) * smoothstep(1.7, 0.4, length(px - ip - vec2(-1.6, -2.0)));
        col = mix(col, eye, smoothstep(1.0, 1.0 - 2.0 * soft, e) * smoothstep(0.0, 0.18, uGazeW));
    }
    if (lid > 0.002) {
        float edge = mix(-1.25, 0.80 - 0.55 * q.x * q.x, lid);
        float skin = smoothstep(1.14, 1.14 - 2.0 * soft, e) * smoothstep(edge + soft, edge - soft, q.y);
        float lash = smoothstep(1.10, 1.0, e) * smoothstep(2.2 * soft, 0.4 * soft, abs(q.y - edge));
        vec3 sk = lidCol * (1.12 - 0.22 * q.y - 0.16 * q.x * q.x);
        col = mix(col, sk, skin);
        col = mix(col, vec3(0.07, 0.03, 0.04), lash * 0.9 * smoothstep(0.0, 0.25, lid));
    }
    return col;
}

vec3 guard_eyes(vec3 base, vec2 epx) {
    if (epx.y > 545.0 && epx.y < 630.0) {
        base = guard_eye(base, epx, vec2(536.5, 574.0), vec2(15.5, 9.2), 0.70, vec2(537.7, 572.0), 5.6,
                         vec3(0.40, 0.34, 0.50), vec3(0.68, 0.61, 0.60), vec3(0.30, 0.185, 0.225), uGaze.xy, uLids.x);
        base = guard_eye(base, epx, vec2(590.0, 606.8), vec2(10.8, 8.0), 0.21, vec2(585.2, 604.5), 5.2,
                         vec3(0.80, 0.70, 0.66), vec3(0.93, 0.85, 0.80), vec3(0.66, 0.40, 0.31), uGaze.xy, uLids.x);
        base = guard_eye(base, epx, vec2(2066.5, 567.5), vec2(14.6, 8.8), -0.56, vec2(2066.0, 567.0), 5.8,
                         vec3(0.64, 0.58, 0.62), vec3(0.60, 0.55, 0.66), vec3(0.27, 0.185, 0.245), uGaze.zw, uLids.y);
        base = guard_eye(base, epx, vec2(2011.0, 601.2), vec2(10.8, 7.8), -0.26, vec2(2015.0, 599.6), 5.4,
                         vec3(0.95, 0.90, 0.85), vec3(0.74, 0.62, 0.54), vec3(0.62, 0.35, 0.23), uGaze.zw, uLids.y);
    }
    return base;
}

// --- Guard puppet: each part turns on its own joint without bending (left guard's coordinates, pixels) ---
// On 4K and HiDPI screens the picture is enlarged with a Catmull-Rom curve: edges stay crisp, not blurred
vec3 picture(sampler2D tex, vec2 uv) {
    if (uCrisp < 0.5) {
        return texture(tex, uv).rgb;
    }
    vec2 size = vec2(textureSize(tex, 0));
    vec2 p = uv * size;
    vec2 mid = floor(p - 0.5) + 0.5;
    vec2 f = p - mid;
    vec2 w0 = f * (-0.5 + f * (1.0 - 0.5 * f));
    vec2 w1 = 1.0 + f * f * (-2.5 + 1.5 * f);
    vec2 w2 = f * (0.5 + f * (2.0 - 1.5 * f));
    vec2 w3 = f * f * (-0.5 + 0.5 * f);
    vec2 wm = w1 + w2;
    vec2 a = (mid - 1.0) / size;
    vec2 b = (mid + w2 / wm) / size;
    vec2 c = (mid + 2.0) / size;
    vec3 sum = texture(tex, b).rgb * wm.x * wm.y
        + (texture(tex, vec2(b.x, a.y)).rgb * w0.y + texture(tex, vec2(b.x, c.y)).rgb * w3.y) * wm.x
        + (texture(tex, vec2(a.x, b.y)).rgb * w0.x + texture(tex, vec2(c.x, b.y)).rgb * w3.x) * wm.y;
    float total = wm.x * wm.y + (w0.y + w3.y) * wm.x + (w0.x + w3.x) * wm.y;
    return clamp(sum / total, 0.0, 1.0);
}

const vec2 RIG_TILE = vec2(704.0, 800.0);
const float RIG_TOP = 396.0;
// Set once in main(): the parts are read inside branches, where the card cannot work out the mipmap level by itself and draws
// thin lines along their borders. The margin keeps the neighbouring part of the sheet out at that level
float rigLod = 0.0;
float rigMargin = 0.5;
const vec2 GUARD_HIP = vec2(290.0, 1100.0);
const vec2 GUARD_NECK = vec2(500.0, 690.0);
const vec2 GUARD_SHOULDER = vec2(560.0, 770.0);
const vec2 GUARD_WRIST = vec2(620.0, 903.0);

// From a pixel of the rotated part to the pixel of the part at rest
vec2 unturn(vec2 p, vec2 pivot, float a) {
    vec2 d = p - pivot;
    float c = cos(a);
    float s = sin(a);
    return pivot + vec2(c * d.x - s * d.y, s * d.x + c * d.y);
}

vec4 rig_part(vec2 p, float col, float row, float unlit) {
    vec2 q = p - vec2(0.0, RIG_TOP);
    if (q.y < rigMargin || q.x > RIG_TILE.x - rigMargin || q.y > RIG_TILE.y - rigMargin) {
        return vec4(0.0);
    }
    q.x = max(q.x, rigMargin);
    vec2 uv = (q + vec2(col, row) * RIG_TILE) / (RIG_TILE * vec2(4.0, 2.0));
    vec4 c = textureLod(uRig, uv, rigLod);
    if (unlit > 0.002) {
        c.rgb = mix(c.rgb, textureLod(uRigDay, uv, rigLod).rgb, unlit);
    }
    return c;
}

// The painted smile line, as a height above the mouth axis; measured from the picture of each guard
float smile_line(float l, float row) {
    float cheek = max((row < 0.5 ? -26.0 : -34.0) - l, 0.0);
    float tip = max(l - (row < 0.5 ? 25.0 : 20.0), 0.0);
    return (row < 0.5 ? -4.6 + 0.08 * l : -8.7 + 0.07 * l) - 0.03 * cheek * cheek - 0.07 * tip * tip;
}

// Yawning mouth: the smile line itself opens. The jaw drops as one piece; teeth and tongue show in the gap.
// relax: (sample position, amount) of the plain skin that covers the rest of the smile on the cheek
vec4 yawn_jaw(inout vec2 p, float k, float row, out vec3 relax) {
    vec2 n = vec2(-0.50, 0.866);
    vec2 d = p - vec2(530.0, 647.0);
    float l = dot(d, vec2(0.866, 0.50));
    float s = dot(d, n) - smile_line(l, row);
    float half_w = 21.0;
    relax = vec3(p + n * (6.0 - s), smoothstep(4.6, 2.6, abs(s)) * smoothstep(2.0 - half_w, -2.0 - half_w, l)
                                    * smoothstep(-52.0, -44.0, l) * smoothstep(0.0, 0.35, k));
    s -= 3.0;                                      // the dark line stays with the upper lip
    l += 2.0;
    float u = min(abs(l) / 36.0, 1.0);
    float drop = 30.0 * k * pow(1.0 - u * u * u, 1.3);
    if (s <= -5.0 || drop < 0.05) {
        return vec4(0.0);
    }
    float open = 30.0 * k;
    float top = -4.5 * smoothstep(0.0, 0.12, k);    // the opening swallows the line
    vec2 q = vec2(l / half_w, (s - 0.5 * (top + 0.97 * open)) / (0.5 * (0.97 * open - top) + 0.3));
    q.x *= 1.0 + 0.16 * q.y;                       // slightly narrow at the top, round at the bottom
    float e = length(q);
    float soft = 1.0 / (0.47 * open + 1.5);
    vec3 col = mix(vec3(0.040, 0.008, 0.014), vec3(0.130, 0.026, 0.034), smoothstep(-0.2, 1.0, q.y));
    float tongue = smoothstep(1.0, 0.70, length(vec2(l / 12.0, (q.y - 0.92) / 0.62)));
    col = mix(col, vec3(0.40, 0.13, 0.145) * (1.1 - 0.35 * abs(q.x)), tongue);
    float teeth = smoothstep(-0.70, -0.80, q.y) * smoothstep(0.62, 0.45, abs(q.x));
    col = mix(col, vec3(0.50, 0.43, 0.37), teeth * 0.85);
    vec3 lip = vec3(0.34, 0.135, 0.125);
    col = mix(col, lip, smoothstep(1.0 - 1.6 * soft, 1.0 - 0.2 * soft, e));
    // The narrow area between mouth and cheek is plain skin
    if (s > 0.0) p -= n * (s < drop ? s - 9.0 * (s / drop) * (1.0 - s / drop) : drop);
    return vec4(col, smoothstep(1.0 + 1.2 * soft, 1.0, e) * smoothstep(0.0, 0.05, k));
}

vec3 suppress_candle_glow(vec3 col, vec2 uv, vec2 center, vec2 radii, float unlit) {
    if (unlit <= 0.005) {
        return col;
    }
    vec2 q = (uv - center) / radii;
    float w = exp(-dot(q, q));
    float warm = clamp((col.r - col.b) * 1.65, 0.0, 1.0) * smoothstep(0.16, 0.78, col.r);
    float luma = dot(col, vec3(0.299, 0.587, 0.114));
    vec3 neutral = vec3(luma * 0.52, luma * 0.48, luma * 0.50);
    return mix(col, neutral, clamp(unlit * w * warm * 0.92, 0.0, 1.0));
}

vec3 draw_unlit_wick(vec3 col, vec2 uv, vec2 wick_base, float unlit) {
    float dy = uv.y - wick_base.y;
    if (dy < -0.0085 || dy > 0.0015) {
        return col;
    }
    float t_h = clamp(-dy / 0.0085, 0.0, 1.0);
    float dx = (uv.x - wick_base.x) * uAspect - sin(t_h * 3.14159265) * 0.0005;
    float w_alpha = (1.0 - smoothstep(0.00055, 0.00105, abs(dx)))
                  * smoothstep(-0.0085, -0.0072, dy)
                  * (1.0 - smoothstep(0.0003, 0.0015, dy));
    return mix(col, vec3(0.08, 0.07, 0.07), clamp(w_alpha * unlit, 0.0, 1.0));
}

vec3 candle_flame(vec2 uv, vec2 wick_base, float scale, float phase, float t) {
    float flick = 0.88 + 0.10 * sin(t * 7.3 + phase)
                + 0.06 * sin(t * 14.1 + phase * 1.9)
                + 0.04 * cos(t * 23.7 + phase * 0.7);
    float sway = (0.0022 * sin(t * 5.8 + phase) + 0.0011 * cos(t * 11.4 + phase * 2.1)) * scale;

    vec2 d = uv - wick_base;
    d.x *= uAspect;

    float flame_h = 0.034 * scale * (0.94 + 0.12 * flick);
    float h = clamp(-d.y / flame_h, 0.0, 1.0);
    float above = smoothstep(0.004 * scale, -0.002 * scale, d.y);

    float dx = d.x - sway * (h * h);
    float half_w = 0.0076 * scale * sin(pow(h, 0.62) * 3.14159265) + 0.0005 * scale;
    float shape_dist = length(vec2(dx / max(1e-5, half_w), max(0.0, (-d.y - flame_h) / (0.004 * scale))));
    float flame_body = smoothstep(1.05, 0.15, shape_dist) * above * (1.0 - smoothstep(0.88, 1.02, h));

    float core_dist = length(vec2(dx / max(1e-5, half_w * 0.50), (h - 0.34) / 0.36));
    float inner_core = smoothstep(1.0, 0.10, core_dist) * above * (0.95 + 0.15 * flick);

    vec2 glow_d = vec2(d.x, d.y + 0.015 * scale);
    float rad_dist = length(glow_d);
    float halo = exp(-rad_dist / (0.062 * scale)) * 0.34 * flick;
    float tight_halo = exp(-rad_dist / (0.018 * scale)) * 0.44 * flick;

    vec3 halo_col = vec3(1.0, 0.50, 0.12) * halo + vec3(1.0, 0.76, 0.32) * tight_halo;
    vec3 body_col = mix(vec3(1.0, 0.48, 0.08), vec3(1.0, 0.88, 0.36), clamp(h * 0.4 + inner_core * 0.6, 0.0, 1.0)) * flame_body * 0.92;
    vec3 core_col = vec3(1.0, 0.98, 0.84) * inner_core * 0.72;
    return halo_col + body_col + core_col;
}

float puddle_ripples(vec2 gp, float t) {
    float r_acc = 0.0;
    for (int layer = 0; layer < 2; layer++) {
        float fl = float(layer);
        vec2 g = gp * (1.8 + 1.1 * fl) + vec2(fl * 7.3, fl * 4.1);
        vec2 id = floor(g);
        vec2 f = fract(g) - 0.5;
        float rnd = hash21(id + fl * 13.7);
        if (rnd > 0.35) {
            vec2 off = (vec2(fract(rnd * 17.3), fract(rnd * 29.1)) - 0.5) * 0.48;
            float d = length(f - off);
            float age = fract(t * (0.75 + 0.35 * rnd) + rnd * 5.0);
            float radius = age * 0.44;
            float ring = smoothstep(0.036, 0.0, abs(d - radius)) * (1.0 - smoothstep(0.50, 1.0, age));
            r_acc += ring * (0.65 + 0.35 * rnd);
        }
    }
    return clamp(r_acc, 0.0, 1.0);
}

vec3 star_tint(float temp) {
    vec3 coolBlue = vec3(0.78, 0.88, 1.00);
    vec3 pureWhite = vec3(0.98, 0.98, 1.00);
    vec3 warmIvory = vec3(1.00, 0.92, 0.78);
    return temp < 0.5
        ? mix(coolBlue, pureWhite, temp * 2.0)
        : mix(pureWhite, warmIvory, (temp - 0.5) * 2.0);
}

vec3 draw_stars(vec2 suv, float t, float starStrength, float moonOcc) {
    float elevFade = smoothstep(0.48, 0.14, suv.y);
    if (elevFade <= 0.001) {
        return vec3(0.0);
    }
    vec3 accum = vec3(0.0);

    // Layer 1: Sparse pinpoint background stars with organic sub-cell positions & magnitude
    vec2 g1 = suv * vec2(92.0 * uAspect, 92.0);
    vec2 id1 = floor(g1);
    vec2 f1 = fract(g1) - 0.5;
    float r1 = hash21(id1);
    if (r1 > 0.980) {
        vec2 off1 = (vec2(hash21(id1 + 17.3), hash21(id1 + 41.7)) - 0.5) * 0.68;
        float d1 = length(f1 - off1);
        float mag1 = pow(fract(r1 * 37.1), 1.6);
        float core1 = exp(-d1 * (24.0 - 7.0 * mag1));
        float tw1 = 0.82 + 0.18 * sin(t * (0.7 + r1 * 1.4) + r1 * 50.0);
        vec3 col1 = star_tint(hash21(id1 + 73.1));
        accum += col1 * core1 * (0.28 + 0.44 * mag1) * tw1;
    }

    // Layer 2: A few brighter hero stars with soft halo & delicate cross glint
    vec2 g2 = suv * vec2(44.0 * uAspect, 44.0);
    vec2 id2 = floor(g2);
    vec2 f2 = fract(g2) - 0.5;
    float r2 = hash21(id2 + 91.7);
    if (r2 > 0.985) {
        vec2 off2 = (vec2(hash21(id2 + 23.1), hash21(id2 + 67.9)) - 0.5) * 0.62;
        vec2 p2 = f2 - off2;
        float d2 = length(p2);
        float core2 = exp(-d2 * 18.0);
        float halo2 = exp(-d2 * 6.5) * 0.18;
        float spikes = max(
            exp(-abs(p2.x) * 38.0 - abs(p2.y) * 8.0),
            exp(-abs(p2.y) * 38.0 - abs(p2.x) * 8.0)
        ) * 0.42;
        float tw2 = 0.84 + 0.16 * sin(t * (0.6 + r2 * 1.2) + r2 * 31.0);
        vec3 col2 = star_tint(hash21(id2 + 113.5));
        accum += col2 * (core2 + halo2 + spikes) * 0.78 * tw2;
    }

    return accum * starStrength * moonOcc * elevFade;
}


// Volumetric cloud with domain warping, lit from the sun/moon direction (x: coverage, y: light)
vec2 cloud_field(vec2 suv, vec2 lightPos) {
    float persp = 1.0 / (0.86 - 0.62 * clamp(suv.y, 0.0, 0.70));
    vec2 p = vec2((suv.x - 0.5) * uAspect * 1.25 * persp - uCloudPhase, persp * 4.4);
    vec2 warp = vec2(vnoise(p * 1.3 + vec2(0.0, uTime * 0.012)), vnoise(p * 1.3 + vec2(5.2, -uTime * 0.010))) - 0.5;
    p += warp * 0.85;
    float d = fbm(p) * 0.70 + fbm(p * 2.3 + vec2(4.2 - uCloudPhase * 0.7, 1.5)) * 0.30;
    vec2 toL = (lightPos - suv) * vec2(uAspect, 1.0);
    toL /= max(0.08, length(toL));
    float dl = fbm(p + toL * vec2(0.22, 0.34)) * 0.70 + 0.15;
    float thresh = mix(0.66, 0.27, uCloudDensity);
    float cover = smoothstep(thresh - 0.10, thresh + 0.20, d);
    float light = clamp(0.52 + (d - dl) * 2.6, 0.0, 1.0);
    return vec2(cover, light);
}

// Ray noise by angle; sampled from the direction vector, so it leaves no seam
float ray_noise(vec2 d, float k, float drift) {
    vec2 n = d / max(length(d), 1e-5);
    return vnoise(n * k + vec2(drift + 40.0, 23.0 - drift));
}

// Moon surface: maria, craters and bright rayed impacts
float moon_height(vec2 p) {
    float h = 0.0;
    float scale = 2.6;
    float amp = 1.0;
    for (int o = 0; o < 2; o++) {
        vec2 g = p * scale + float(o) * 11.3;
        vec2 id = floor(g);
        for (int j = -1; j <= 1; j++) {
            for (int i = -1; i <= 1; i++) {
                vec2 c = id + vec2(float(i), float(j));
                vec2 rnd = hash22(c);
                float r = 0.10 + 0.40 * rnd.x * rnd.x * rnd.y;
                float d = length(g - c - 0.25 - 0.5 * rnd) / r;
                h += amp * smoothstep(0.30, 0.60, rnd.x) * (smoothstep(0.55, 1.0, d) * smoothstep(1.45, 1.0, d) - 0.75 * smoothstep(0.95, 0.35, d)) * r;
            }
        }
        scale *= 2.1;
        amp *= 0.62;
    }
    return h;
}

// The dark plains (maria) of the real Moon at their places on the disc: centre xy, radius zw
float moon_maria(vec2 p) {
    const vec4 M[12] = vec4[12](
        vec4(-0.26, -0.52, 0.31, 0.27), vec4(0.27, -0.46, 0.18, 0.17), vec4(0.47, -0.15, 0.23, 0.18),
        vec4(0.80, -0.29, 0.085, 0.13), vec4(0.73, 0.13, 0.12, 0.19), vec4(0.53, 0.27, 0.09, 0.09),
        vec4(-0.70, -0.20, 0.22, 0.42), vec4(-0.22, 0.34, 0.22, 0.17), vec4(-0.58, 0.41, 0.11, 0.12),
        vec4(-0.02, -0.83, 0.46, 0.055), vec4(0.06, -0.22, 0.10, 0.08), vec4(-0.40, 0.03, 0.23, 0.20));
    vec2 w = p + (vec2(fbm(p * 4.0 + 3.1), fbm(p * 4.0 + 17.7)) - 0.45) * 0.26
           + (vec2(fbm(p * 11.0 + 5.3), fbm(p * 11.0 + 29.1)) - 0.45) * 0.10;
    float clear = 1.0;
    for (int i = 0; i < 12; i++) {
        float d = length((w - M[i].xy) / M[i].zw);
        clear *= 1.0 - 0.80 * smoothstep(1.52, 0.55, d);
    }
    return 1.0 - clear;
}

// Young rayed crater: a bright spot and irregular, stretching rays
float moon_rays(vec2 p, vec2 c, float size, float reach, float seed) {
    vec2 d = p - c;
    float r = length(d);
    float ray = pow(ray_noise(d, 4.2, seed), 2.0) * 0.95 + 0.14;
    return exp(-r * r / (size * size)) * 0.7 + ray * exp(-r / reach) * smoothstep(size * 0.4, size * 1.6, r);
}

vec3 draw_moon(vec2 uv, vec3 sky, float cloudA, float t) {
    vec2 md = (uv - MOON_C) * vec2(uAspect, 1.0);
    float r = length(md) / MOON_R;
    float phi = uMoonPhase * 6.2831853;
    vec3 L = normalize(vec3(sin(phi) * uMoonHemi, 0.10, -cos(phi)));
    float glowAmt = uMoonKeep * uMoonKeep * mix(0.30, 1.0, uMoonIllum);
    float sil = max(r - 1.0, 0.0);

    // The glow is multiplied by the sky's own texture: clouds shine, gaps stay dark.
    float skyLuma = dot(sky, vec3(0.299, 0.587, 0.114));
    float texture_gain = 0.55 + 1.5 * smoothstep(0.06, 0.46, skyLuma) + 0.45 * cloudA;
    // Romantic moon: warm white near the disc, turning to rose and lilac further out and fading without a break (no ring)
    vec3 glow = vec3(1.00, 0.94, 0.84) * 0.25 / (1.0 + sil * sil * 14.0 + sil * 3.6)
              + vec3(1.00, 0.84, 0.80) * 0.23 * texture_gain / (1.0 + sil * sil * 1.5)
              + vec3(0.74, 0.66, 0.96) * exp(-sil * 0.36) * 0.13 * texture_gain;
    glow *= glowAmt * (1.0 - 0.10 * cloudA);
    // Behind thick cloud (rain, snow, fog) the disc cannot be made out; only a soft brightness remains
    glow += vec3(1.00, 0.90, 0.80) * 0.34 * uMoonHaze * uMoonKeep * mix(0.35, 1.0, uMoonIllum) * exp(-r * r * 0.75) * (1.15 - 0.45 * cloudA);

    // The light comes from the lit side only: over the dark side and just beyond it the glow is weak
    vec2 q = md / MOON_R * min(1.0, 0.8 / max(r, 0.001));       // beyond the edge, the nearest part of the disc counts
    float toSun = dot(normalize(vec3(q.x, -q.y, sqrt(max(0.0, 1.0 - dot(q, q))))), L);
    float shade = 1.0 - smoothstep(-0.05 - sil * 0.8, 0.28 + sil * 0.8, toSun);
    glow *= 1.0 - 0.80 * shade * exp(-sil * 1.6) * (1.0 - uMoonHaze);
    vec3 col = 1.0 - (1.0 - clamp(sky, 0.0, 1.0)) * (1.0 - clamp(glow, 0.0, 0.96));
    float px = fwidth(r) * 1.1;
    float disc = smoothstep(1.0 + px, 1.0 - px, r) * smoothstep(0.04, 0.85, uMoonKeep) * (1.0 - uMoonHaze);   // faint at dusk, distinct in the dark
    if (disc > 0.001) {
        float ca = 0.9659;
        float sa = -0.2588;
        vec2 p = md / MOON_R;
        p = vec2(p.x * ca - p.y * sa, p.x * sa + p.y * ca);
        float z = sqrt(max(0.0, 1.0 - dot(p, p)));
        vec2 sp = p / (0.55 + 0.45 * z);
        float e = 0.012;
        float h0 = moon_height(sp);
        vec2 grad = vec2(moon_height(sp + vec2(e, 0.0)) - h0, moon_height(sp + vec2(0.0, e)) - h0) / e;
        // Relief appears only at the shadow line; lit from the front, the surface looks flat
        float facing = dot(normalize(vec3(p.x, -p.y, z)), L);
        float graze = smoothstep(0.75, 0.05, facing);
        vec3 N = normalize(vec3(p.x, -p.y, z) + vec3(-grad.x, grad.y, 0.0) * mix(0.004, 0.055, graze));
        float fine = fbm(sp * 7.0 + 2.0);
        float grain = fbm(sp * 19.0 + 9.0);
        float maria = moon_maria(p) * (0.55 + 0.80 * fine);
        float rays = moon_rays(p, vec2(-0.13, 0.68), 0.045, 0.38, 2.0)
                   + 0.75 * moon_rays(p, vec2(-0.33, -0.16), 0.035, 0.12, 9.0)
                   + 0.55 * moon_rays(p, vec2(-0.60, -0.14), 0.022, 0.07, 15.0)
                   + 0.60 * moon_rays(p, vec2(-0.67, -0.40), 0.020, 0.05, 21.0);
        vec3 albedo = mix(vec3(1.00, 0.965, 0.890), vec3(0.540, 0.500, 0.490), clamp(maria, 0.0, 1.0) * 0.88);
        albedo *= 0.80 + 0.26 * fine + 0.20 * grain;
        albedo += vec3(0.20, 0.188, 0.160) * rays;
        float ndl = dot(N, L);
        float term = smoothstep(-0.05, 0.28, dot(normalize(vec3(p.x, -p.y, z)), L));
        float lit = term * (0.76 + 0.32 * clamp(ndl, 0.0, 1.0));
        // The dark side cannot be darker than the sky: it blends into it, and earthshine shows it faintly at crescent
        vec3 earth = col + vec3(0.050, 0.052, 0.066) * (1.0 - uMoonIllum) * (0.55 + 0.6 * fine - 0.55 * maria);
        vec3 surf = albedo * lit * 1.06 + earth * (1.0 - term);
        surf += vec3(1.0, 0.92, 0.78) * pow(1.0 - z, 3.0) * term * 0.10;
        // Bright without burning out the craters: only the lightest tones saturate softly
        vec3 hot = surf * mix(1.0, 1.13, term);
        surf = mix(hot, 0.80 + 0.20 * (1.0 - exp(-(hot - 0.80) / 0.20)), step(0.80, hot));
        // A cloud passing in front does not put the moon out; light seeps through
        vec2 wp = vec2(md.x * 5.0 - uCloudPhase * 3.0, md.y * 15.0 + md.x * 2.5);
        wp += (vnoise(wp * 0.8 + 3.0) - 0.5) * 1.3;
        float wisp = smoothstep(0.50, 0.80, fbm(wp + 7.0) + 0.10 * cloudA) * smoothstep(0.40, 0.75, uCloudDensity);
        vec3 lit_cloud = mix(sky, vec3(0.90, 0.80, 0.80), 0.62);
        surf = mix(surf, lit_cloud, wisp * 0.50 * term);
        surf = mix(surf, col, (1.0 - smoothstep(0.35, 0.90, uMoonKeep)) * 0.50);    // faint at dusk
        col = mix(col, surf, disc);
    }
    return col;
}

// Branching fork of lightning
float bolt(vec2 uv, float seed) {
    float x0 = 0.24 + 0.52 * hash21(vec2(seed, 3.1));
    x0 += x0 > 0.42 && x0 < 0.58 ? 0.17 : 0.0;
    float endY = 0.36 + 0.22 * hash21(vec2(seed, 7.7));
    float acc = 0.0;
    float jag = (vnoise(vec2(uv.y * 14.0, seed)) - 0.5) * 0.075 + (vnoise(vec2(uv.y * 52.0, seed + 4.0)) - 0.5) * 0.020;
    float lean = (hash21(vec2(seed, 9.0)) - 0.5) * 0.28;
    float cx = x0 + lean * uv.y + jag;
    float d = abs(uv.x - cx) * uAspect;
    float fade = smoothstep(endY, endY - 0.10, uv.y);
    acc += (exp(-d * 900.0) * 1.6 + 0.0011 / (d + 0.004)) * fade;
    for (int b = 0; b < 3; b++) {
        float fb = float(b);
        float by = 0.08 + 0.10 * fb + 0.05 * hash21(vec2(seed, fb));
        float dir = hash21(vec2(seed + fb, 5.0)) > 0.5 ? 1.0 : -1.0;
        float dy = uv.y - by;
        if (dy > 0.0) {
            float bjag = (vnoise(vec2(uv.y * 40.0, seed + 20.0 + fb)) - 0.5) * 0.030;
            float bx = x0 + lean * by + (vnoise(vec2(by * 14.0, seed)) - 0.5) * 0.075 + dir * dy * 0.62 + bjag * min(1.0, dy * 20.0);
            float bd = abs(uv.x - bx) * uAspect;
            acc += (exp(-bd * 1300.0) * 0.8 + 0.0004 / (bd + 0.004)) * smoothstep(0.17, 0.04, dy) * fade;
        }
    }
    return acc;
}

float glint(vec2 uv, vec2 c, float size, float phase, float t) {
    float k = pow(max(0.0, sin(t * 0.55 + phase)), 22.0);
    vec2 d = abs((uv - c) * vec2(uAspect, 1.0)) / size;
    return k * (exp(-dot(d, d) * 9.0) + 0.75 * exp(-d.x * 2.6 - d.y * 26.0) + 0.75 * exp(-d.y * 2.6 - d.x * 26.0));
}

float arc_tip(vec2 uv, vec2 c, float t) {
    vec2 d = (uv - c) * vec2(uAspect, 1.0);
    float r = length(d);
    float a = atan(d.y, d.x);
    float fl = 0.0;
    for (int i = 0; i < 3; i++) {
        float s = floor(t * 17.0) + float(i) * 13.0;
        float ta = (hash21(vec2(s, c.x * 91.0)) - 0.5) * 6.28;
        float wob = (vnoise(vec2(r * 190.0, s)) - 0.5) * 1.1;
        float da = abs(atan(sin(a - ta - wob), cos(a - ta - wob)));
        fl += exp(-da * r * 1500.0) * smoothstep(0.050, 0.006, r);
    }
    return fl * 0.9 + exp(-r * 105.0) * 0.8;
}

void main() {
    vec2 suv = clamp(vSceneUv, 0.0, 1.0);
    float t = uTime;

    // 0. The guards breathe, sway in the wind and shiver in the cold (a soft bend of 1-3 pixels)
    vec2 fuv = suv;
    for (int g = 0; g < 2; g++) {
        float side = g == 0 ? -1.0 : 1.0;
        float ph = g == 0 ? 0.0 : 2.1;
        vec2 head = vec2(0.5 + side * 0.283, 0.355);
        vec2 chest = vec2(0.5 + side * 0.350, 0.560);
        vec2 dh = (suv - head) / vec2(0.060, 0.125);
        vec2 dc = (suv - chest) / vec2(0.085, 0.170);
        float wh = exp(-dot(dh, dh));
        float wc = exp(-dot(dc, dc));
        float breath = sin(t * 1.15 + ph);
        fuv -= vec2(0.0, -0.00095) * breath * wh;
        fuv -= (suv - chest) * 0.0070 * breath * wc;
        fuv -= (g == 0 ? uGaze.xy : uGaze.zw) * uGazeW * vec2(0.0011, 0.0013) * wh;   // the head turns slightly too
        fuv.x -= (0.0011 * sin(t * 0.43 + ph * 1.7) + uWind * 0.0011 * sin(t * 2.3 + ph + suv.y * 5.0)) * wh;
        float shiver = uCold * smoothstep(0.35, 0.95, sin(t * 0.72 + ph * 2.0));
        fuv.x += shiver * 0.00062 * sin(t * 47.0 + ph) * (wh + 0.45 * wc);
    }
    // The bush rustles as the rabbit comes out
    if (uRustle.z > 0.001) {
        vec2 dr = (suv - uRustle.xy) / vec2(0.022, 0.034);
        float wr = exp(-dot(dr, dr)) * uRustle.z;
        fuv.x += wr * 0.0032 * sin(t * 31.0 + suv.y * 160.0);
    }

    float unlit = 1.0 - clamp(uCandleStrength, 0.0, 1.0);
    vec3 base = picture(uTex, fuv);
    // By day the painted light of the mushrooms, lanterns and fireflies goes out
    if (unlit > 0.005) {
        base = mix(base, picture(uDayTex, fuv), unlit);
    }
    vec3 maps = texture(uSkyMask, fuv).rgb;
    // Now and then they yawn or stretch; the right guard mirrors the left (axis x = 1301)
    int side = suv.x < 0.5 ? 0 : 1;
    vec2 flip = vec2(side == 0 ? 1.0 : -1.0, 1.0);
    vec2 orig = side == 0 ? vec2(0.0) : vec2(2602.0, 1.0);
    vec2 rp = (fuv * vec2(2560.0, 1440.0) - orig) * flip;
    rigLod = log2(max(abs(dFdx(vSceneUv.x)) * 2560.0, 1.0));
    rigMargin = 0.5 * exp2(ceil(rigLod - 0.01));
    bool rigged = uPose[side].w > 0.0 && rp.x < 760.0 && rp.y > 330.0 && rp.y < 1194.0;
    if (rigged) {
        float row = float(side);
        vec4 pose = uPose[side];
        // Background: with the moving parts of the guard erased
        vec4 plate = rp.y > RIG_TOP + 0.5 + rigMargin && rp.x < RIG_TILE.x - 0.5 - rigMargin && rp.y < RIG_TOP + RIG_TILE.y - rigMargin ? rig_part(rp, 0.0, row, unlit) : vec4(base, 1.0 - maps.r);
        float was = max(rig_part(rp, 1.0, row, 0.0).a, rig_part(rp, 3.0, row, 0.0).a);
        vec4 acc = vec4(plate.rgb * plate.a, plate.a);
        vec2 cover = maps.gb * (1.0 - was);
        vec2 at = rp;

        vec2 q = unturn(rp - uJoint[side].zw + GUARD_SHOULDER, GUARD_SHOULDER, uArm[side].z);
        vec4 c = rig_part(q, 2.0, row, unlit);
        acc = mix(acc, vec4(c.rgb, 1.0), c.a);
        cover = mix(cover, vec2(1.0, 0.0), c.a);

        q = unturn(rp, GUARD_WRIST, uArm[side].w);
        c = q.y > 780.0 ? rig_part(q, 3.0, row, unlit) : vec4(0.0);
        acc = mix(acc, vec4(c.rgb, 1.0), c.a);
        cover = mix(cover, vec2(1.0, texture(uSkyMask, (orig + flip * q) / vec2(2560.0, 1440.0)).b), c.a);
        at = c.a > 0.5 ? q : at;

        q = unturn(rp, GUARD_HIP, pose.x);
        c = rig_part(q, 1.0, row, unlit);
        acc = mix(acc, vec4(c.rgb, 1.0), c.a);
        cover = mix(cover, vec2(1.0, texture(uSkyMask, (orig + flip * q) / vec2(2560.0, 1440.0)).b), c.a);
        at = c.a > 0.5 ? q : at;

        q = unturn(rp - uJoint[side].xy + GUARD_NECK, GUARD_NECK, pose.x + pose.y);
        if (q.y < 780.0) {
            vec3 relax;
            vec4 mouth = yawn_jaw(q, pose.z, row, relax);
            c = rig_part(q, 3.0, row, unlit);
            c.rgb = guard_eyes(c.rgb, orig + flip * q);
            if (relax.z > 0.0) {
                c.rgb = mix(c.rgb, rig_part(relax.xy, 3.0, row, unlit).rgb, relax.z);
            }
            c = mix(c, vec4(mouth.rgb, 1.0), mouth.a);
            acc = mix(acc, vec4(c.rgb, 1.0), c.a);
            cover = mix(cover, vec2(1.0, texture(uSkyMask, (orig + flip * q) / vec2(2560.0, 1440.0)).b), c.a);
            at = c.a > 0.5 ? q : at;
        }
        // At the first moment of the movement the original picture passes to the puppet unnoticed
        vec4 still = vec4(guard_eyes(base, fuv * vec2(2560.0, 1440.0)) * (1.0 - maps.r), 1.0 - maps.r);
        acc = mix(still, acc, pose.w);
        base = acc.rgb / max(acc.a, 0.002);
        maps = vec3(1.0 - acc.a, mix(maps.gb, cover, pose.w));
        fuv = (orig + flip * at) / vec2(2560.0, 1440.0);
    } else {
        base = guard_eyes(base, fuv * vec2(2560.0, 1440.0));
    }
    float skyMask = maps.r;
    float guard = maps.g;
    float ledge = maps.b;
    float origLuma = dot(base, vec3(0.299, 0.587, 0.114));
    vec3 skyBase = vec3(0.0);

    if (skyMask > 0.002) {
        // 1. Clean sky plate; the painted clouds drift very slightly
        vec2 flow = vec2(vnoise(suv * 5.0 + t * 0.030), vnoise(suv * 5.0 + 9.0 - t * 0.026)) - 0.5;
        vec3 plate = texture(uSkyPlate, suv + flow * 0.0065).rgb;
        float hy = clamp(suv.y / 0.64, 0.0, 1.0);
        vec3 skyGrad = mix(uSkyTop, uSkyMid, smoothstep(0.0, 0.48, hy));
        skyGrad = mix(skyGrad, uSkyHorizon, smoothstep(0.35, 1.0, hy));
        vec2 cdL = (suv - vec2(0.130, 0.265)) / vec2(0.050, 0.120);
        vec2 cdR = (suv - vec2(0.862, 0.269)) / vec2(0.050, 0.120);
        float cHalo = clamp(max(exp(-dot(cdL, cdL)), exp(-dot(cdR, cdR))) * unlit * 1.3, 0.0, 1.0);
        float plateLuma = mix(dot(plate, vec3(0.299, 0.587, 0.114)), 0.24, cHalo);
        skyBase = mix(plate, skyGrad * (0.84 + 0.32 * plateLuma), mix(uSkyReplace, 1.0, cHalo));

        // 2. Stars
        if (uStarStrength > 0.01) {
            float mDist = length((suv - MOON_C) * vec2(uAspect, 1.0));
            float occ = mix(1.0, smoothstep(MOON_R * 1.02, MOON_R * 2.6, mDist), smoothstep(0.02, 0.2, uMoonKeep));
            skyBase += draw_stars(suv, t, uStarStrength, occ);
        }

        // 3. Clouds: lit by the sun by day and by the moon at night
        float nightK = 1.0 - uDaylight;
        vec2 lightPos = mix(MOON_C, uSunPos, step(0.02, uSunIntensity));
        vec2 cf = cloud_field(suv, lightPos);
        float cloudAlpha = cf.x * (0.42 + 0.55 * uCloudDensity) * smoothstep(0.66, 0.30, suv.y);
        cloudAlpha *= mix(0.40, 1.0, clamp(max(uSkyReplace, uCloudDark * 1.4), 0.0, 1.0));
        vec3 cloudCol = mix(uCloudDarkRgb, uCloudBrightRgb, clamp(cf.y * (1.05 - 0.55 * uCloudDark) + 0.10, 0.0, 1.0));
        float sunNear = exp(-length((suv - uSunPos) * vec2(uAspect, 1.0)) * 3.2) * uSunIntensity;
        cloudCol += uSunColor * sunNear * (0.28 + 0.55 * cf.x * (1.0 - cf.x) * 4.0 * cf.y);
        float moonNear = exp(-length((suv - MOON_C) * vec2(uAspect, 1.0)) * 5.0) * uMoonKeep * nightK * uMoonIllum;
        cloudCol += vec3(0.96, 0.84, 0.90) * moonNear * (0.20 + 0.95 * cf.x * (1.0 - cf.x) * 4.0 * cf.y);
        skyBase = mix(skyBase, cloudCol, clamp(cloudAlpha, 0.0, 0.97));

        // 4. Moon
        if (uMoonKeep > 0.01) {
            skyBase = draw_moon(suv, skyBase, cloudAlpha, t);
        }

        // 5. Sun: light is added up unbounded and exposed at the end, so the disc burns out to white
        // and melts into its own glare. Clouds dim the disc itself but spread its light around it.
        if (uSunIntensity > 0.01) {
            vec2 sd = (suv - uSunPos) * vec2(uAspect, 1.0);
            float sr = length(sd);
            float through = exp(-cloudAlpha * 3.4);
            float veil = smoothstep(0.35, 0.95, uCloudDensity);      // overcast: no outline, only a bright patch
            float disc = smoothstep(0.030, 0.014, sr) * 6.0 * through * (1.0 - veil);
            float glare = 0.0034 / (sr * sr + 0.0007) * mix(0.35, 1.0, through) * (1.0 - veil);
            float patchy = (exp(-sr * sr * 420.0) * 2.6 + exp(-sr * 13.0) * 1.5) * veil * (0.30 + 0.70 * through) * (0.75 + 0.50 * cf.y);
            float haze = exp(-sr * 3.4) * 0.42 * mix(0.70, 1.0, through);
            float rn = ray_noise(sd, 2.2, t * 0.022) * 0.60 + ray_noise(sd, 5.5, -t * 0.030) * 0.40;
            float rays = smoothstep(0.36, 0.84, rn) * smoothstep(0.02, 0.12, sr) * exp(-sr * 3.4) * uGodrayStrength * 0.42;
            vec3 hot = mix(uSunColor, vec3(1.0, 0.97, 0.90), 0.45);
            vec3 sun = (hot * (disc + glare + patchy) + uSunColor * haze) * uSunIntensity + uSunColor * rays * (0.45 + 0.55 * through);
            skyBase = 1.0 - (1.0 - clamp(skyBase, 0.0, 1.0)) * exp(-sun);
        }

        // 6. Lightning: lights the clouds from within, then the fork strikes
        if (uLightningFlash > 0.001) {
            vec2 sc = vec2(0.24 + 0.52 * hash21(vec2(uLightningSeed, 3.1)), 0.12);
            float near = exp(-length((suv - sc) * vec2(uAspect, 1.0)) * 2.4);
            skyBase += vec3(0.62, 0.66, 1.0) * uLightningFlash * (0.16 + 0.75 * near * (0.35 + cf.x * cf.y * 1.5));
            skyBase += vec3(0.86, 0.88, 1.0) * bolt(suv, uLightningSeed) * uLightningFlash;
        }
    }

    // 7. Foreground light
    vec3 fgBase = base;
    if (unlit > 0.005) {
        fgBase = suppress_candle_glow(fgBase, suv, vec2(0.108, 0.285), vec2(0.068, 0.145), unlit);
        fgBase = suppress_candle_glow(fgBase, suv, vec2(0.888, 0.288), vec2(0.068, 0.145), unlit);
        fgBase = suppress_candle_glow(fgBase, suv, vec2(0.289, 0.748), vec2(0.032, 0.048), unlit);
        fgBase = suppress_candle_glow(fgBase, suv, vec2(0.717, 0.745), vec2(0.032, 0.048), unlit);
    }
    vec3 fgCol = fgBase * uFgTint * uFgBright;
    // The painting is lit for night: lift the shadows by day so the figures sit well against the sky
    float day = uDaylight * (1.0 - 0.45 * uCloudDark);
    fgCol = mix(fgCol, pow(max(fgCol, 0.0), vec3(0.80)) * vec3(1.05, 1.04, 0.99), day * 0.62);
    float horizonWrap = smoothstep(0.48, 0.62, suv.y) * (1.0 - smoothstep(0.62, 0.72, suv.y));
    fgCol = mix(fgCol, uSkyHorizon * (0.65 + 0.35 * origLuma), horizonWrap * uSkyReplace * 0.14);
    // Moonlight falls on the scene: a silver sheen along the path towards the moon, a slight cool light around it
    float moonLit = uMoonKeep * uMoonIllum * (1.0 - uDaylight) * (1.0 - 0.8 * smoothstep(0.35, 0.95, uCloudDensity));
    if (moonLit > 0.01) {
        float down = clamp((suv.y - 0.72) / 0.28, 0.0, 1.0);
        float lane = exp(-pow((suv.x - mix(0.535, 0.60, down)) / mix(0.030, 0.115, down), 2.0)) * smoothstep(0.725, 0.78, suv.y) * (1.0 - 0.45 * down);
        float stone = smoothstep(0.06, 0.55, origLuma);
        fgCol += vec3(0.86, 0.82, 0.96) * 1.15 * moonLit * (1.0 - guard) * (lane * (0.05 + 0.26 * stone) + 0.045 * stone * smoothstep(0.42, 0.60, suv.y));
    }
    // Light from the sky on the top edges (sun / moon)
    vec3 rimCol = uSunColor * uSunIntensity * 0.30 + vec3(0.66, 0.76, 1.0) * moonLit * 0.24;
    fgCol += rimCol * pow(ledge, 2.0) * (1.0 - uSnowCover);

    // Perspective of the path / ground
    float ground = smoothstep(0.700, 0.760, suv.y) * (1.0 - guard);
    float tRoad = clamp((suv.y - 0.725) / 0.275, 0.0, 1.0);
    float roadHalfW = mix(0.052, 0.305, tRoad);
    float road = smoothstep(0.722, 0.758, suv.y) * smoothstep(roadHalfW + 0.018, roadHalfW - 0.014, abs(suv.x - 0.500));
    float depth = 1.0 / max(0.055, suv.y - 0.665);
    vec2 gp = vec2((suv.x - 0.500) * depth * 1.15, depth * 0.55);

    // 8. Rain: wet stone, puddles, wet shine and running drops on the figures
    if (uWetness > 0.01) {
        fgCol *= mix(1.0, 0.72 + 0.12 * origLuma, road * uWetness);
        float puddle = smoothstep(0.44, 0.62, fbm(gp * 0.85 + vec2(2.3, 1.1))) * road * uWetness;
        if (puddle > 0.005) {
            vec3 refl = mix(uSkyHorizon, uSkyMid, clamp(tRoad * 0.75, 0.0, 1.0)) * (0.70 + 0.35 * uMoonKeep + 0.45 * uSunIntensity);
            // Trembling reflection of the tower
            float wob = (vnoise(vec2(gp.x * 6.0, gp.y * 9.0 + t * 1.6)) - 0.5) * 0.010;
            vec2 ruv = vec2(suv.x + wob, clamp(1.438 - suv.y * 1.0, 0.0, 0.72));
            vec3 mirror = texture(uTex, ruv).rgb * uFgTint * (1.0 - texture(uSkyMask, ruv).r);
            refl = mix(refl, mirror + refl * 0.35, 0.55 * smoothstep(0.10, 0.04, abs(suv.x - 0.5)));
            refl += vec3(0.95, 0.52, 0.16) * (0.14 * uCandleStrength * (1.0 - tRoad * 0.45));
            refl += vec3(0.62, 0.74, 0.98) * uLightningFlash * 0.55;
            fgCol = mix(fgCol, mix(fgCol * 0.55, refl, 0.70), puddle * 0.82);
        }
        float rip = puddle_ripples(gp * 1.4, t) * road * uRainAmount;
        fgCol += vec3(0.78, 0.88, 1.0) * rip * (0.10 + 0.24 * puddle);

        // The cards, armour and tower get wet
        float wet = uWetness * (guard * 0.95 + 0.30 * (1.0 - guard) * (1.0 - road) * smoothstep(0.80, 0.70, suv.y));
        vec3 wetCol = pow(max(fgCol, 0.0), vec3(1.18)) * 0.90;
        wetCol += vec3(0.60, 0.72, 0.95) * smoothstep(0.42, 0.95, origLuma) * 0.10;
        fgCol = mix(fgCol, wetCol, wet);
        if (guard > 0.2) {
            float drops = 0.0;
            for (int k = 0; k < 2; k++) {
                float fk = float(k);
                float cols = 150.0 + 90.0 * fk;
                float gx = fuv.x * uAspect * cols + (vnoise(vec2(fuv.y * 26.0, fuv.x * 40.0 + fk)) - 0.5) * 0.9;
                float cid = floor(gx);
                float rnd = hash21(vec2(cid, 5.0 + fk));
                float spd = 0.045 + 0.10 * rnd;
                float yy = fuv.y * 3.2 - t * spd * (0.6 + 0.8 * vnoise(vec2(t * 0.7, cid))) + rnd * 9.0;
                float seg = fract(yy);
                float on = step(0.45, hash21(vec2(cid, floor(yy) + fk * 7.0)));
                float lx = abs(fract(gx) - 0.5);
                float trail = smoothstep(0.17, 0.03, lx) * smoothstep(0.55, 0.985, seg) * step(seg, 0.985);
                float bead = smoothstep(0.34, 0.08, length(vec2(lx, (seg - 0.985) * 13.0)));
                drops += on * (trail * 0.30 + bead * 0.95);
            }
            fgCol += vec3(0.72, 0.84, 1.0) * drops * guard * uRainAmount * (0.13 + 0.26 * origLuma);
        }
    }

    // 9. Snow: gathers on top surfaces, covers the ground and grass, frosts the figures
    vec3 snowLight = mix(vec3(0.52, 0.58, 0.86), vec3(0.95, 0.97, 1.0), uDaylight) * (0.94 + 0.10 * uFgBright);
    if (uSnowCover > 0.004) {
        float lump = vnoise(fuv * vec2(uAspect * 70.0, 60.0)) * 0.55 + vnoise(fuv * vec2(uAspect * 190.0, 150.0)) * 0.45;
        float limit = 1.0 - uSnowCover * (0.52 + 0.55 * lump);
        float cap = smoothstep(limit - 0.09, limit + 0.09, ledge) * step(0.02, ledge) * (1.0 - skyMask);
        vec3 capCol = snowLight * (0.70 + 0.34 * smoothstep(limit, 1.0, ledge) + 0.10 * lump);
        capCol += vec3(1.0, 0.62, 0.28) * uCandleStrength * 0.20 * exp(-pow((abs(suv.x - 0.5) - 0.36) / 0.10, 2.0));
        fgCol = mix(fgCol, capCol, clamp(cap, 0.0, 1.0) * 0.96);

        float drift = fbm(gp * vec2(1.3, 1.6) + 7.0);
        float edge = smoothstep(0.42, 0.10, abs(suv.x - 0.5) - roadHalfW * 0.92);
        float off = (1.0 - road) * smoothstep(roadHalfW + 0.21, roadHalfW + 0.10, abs(suv.x - 0.5));
        float path = road * smoothstep(0.62 - 0.34 * uSnowCover, 0.76 - 0.24 * uSnowCover, drift) * (0.42 + 0.40 * abs(suv.x - 0.5) / roadHalfW);
        float grass = off * smoothstep(0.14, 0.40, origLuma + (drift - 0.36) * 0.9) * 0.80;
        float gsnow = ground * edge * uSnowCover * clamp(path + grass, 0.0, 0.88);
        fgCol = mix(fgCol, snowLight * (0.70 + 0.40 * drift + 0.18 * origLuma), gsnow);
        float spark = step(0.9965, hash21(floor(suv * vec2(1280.0, 720.0)))) * pow(0.5 + 0.5 * sin(t * 1.9 + suv.x * 900.0), 8.0);
        fgCol += spark * (gsnow + cap) * vec3(0.8, 0.9, 1.0) * 0.55;

        // Frost: cool colour + grains clinging to cloth and card
        float flecks = smoothstep(0.80, 0.93, vnoise(fuv * vec2(uAspect * 330.0, 330.0))) * smoothstep(0.35, 0.75, vnoise(fuv * vec2(30.0, 17.0)));
        fgCol = mix(fgCol, fgCol * vec3(0.88, 0.97, 1.12) + vec3(0.025, 0.035, 0.055), guard * uSnowCover * 0.75);
        fgCol = mix(fgCol, snowLight, flecks * guard * uSnowCover * 0.60);
    }

    // 10. In a storm, electricity on the spear tips and cold rim light at each flash
    vec3 extra = vec3(0.0);
    if (uStorm > 0.02) {
        float pulse = uStorm * (0.22 * smoothstep(0.55, 0.95, vnoise(vec2(t * 1.3, 2.0))) + 1.25 * uLightningFlash);
        extra += vec3(0.60, 0.72, 1.0) * (arc_tip(suv, vec2(0.3303, 0.1690), t) + arc_tip(suv, vec2(0.6866, 0.1670), t + 3.0)) * pulse;
    }
    fgCol += vec3(0.62, 0.74, 1.0) * uLightningFlash * (0.10 + 0.75 * pow(ledge, 1.5) + 0.16 * guard * origLuma);

    // 11. In sunny weather, a golden glint moving over armour and spears
    if (uSunny > 0.02) {
        float sweep = exp(-pow((fract(t * 0.045) * 1.9 - 0.45 - suv.x * 0.8 - suv.y * 0.35) * 13.0, 2.0));
        float metal = smoothstep(0.10, 0.34, base.r - base.b) * smoothstep(0.30, 0.72, origLuma) * (1.0 - smoothstep(0.80, 0.97, suv.y));
        fgCol += vec3(1.0, 0.86, 0.52) * metal * sweep * 0.42 * uSunny * max(guard, step(suv.y, 0.40));
        extra += vec3(1.0, 0.94, 0.76) * uSunny * (
            glint(suv, vec2(0.3455, 0.2620), 0.040, 0.0, t) + glint(suv, vec2(0.6720, 0.2560), 0.040, 2.4, t)
          + glint(suv, vec2(0.2050, 0.3720), 0.026, 4.0, t) + glint(suv, vec2(0.8190, 0.3560), 0.026, 5.3, t)
          + glint(suv, vec2(0.1260, 0.4200), 0.026, 1.2, t));
    }

    vec3 sceneCol = mix(fgCol, skyBase, skyMask);
    // Sun and moonlight spill slightly over the foreground (cinematic bloom)
    float sunSpill = exp(-length((suv - uSunPos) * vec2(uAspect, 1.0)) * 4.2) * uSunIntensity * (1.0 - uCloudDark);
    float moonSpill = exp(-length((suv - MOON_C) * vec2(uAspect, 1.0)) * 6.5) * uMoonKeep * uMoonIllum * (1.0 - uDaylight);
    sceneCol += (uSunColor * sunSpill * 0.20 + vec3(0.84, 0.74, 0.92) * moonSpill * (0.04 + 0.22 * smoothstep(0.02, 0.60, origLuma))) * (1.0 - skyMask);
    // After dark the dial is lit softly from within, as on a real clock tower; the stone around it stays dark
    float lamp = uCandleStrength * (1.0 - uDaylight);
    if (lamp > 0.01) {
        float dd = length((suv - vec2(0.4994, 0.2936)) * vec2(uAspect, 1.0));
        sceneCol *= mix(vec3(1.0), vec3(1.10, 1.035, 0.90), lamp * smoothstep(0.074, 0.062, dd));
        sceneCol += vec3(1.0, 0.72, 0.38) * lamp * 0.035 * exp(-max(dd - 0.070, 0.0) * 30.0) * smoothstep(0.066, 0.078, dd) * (1.0 - skyMask);
    }
    sceneCol += extra;

    if (unlit > 0.01) {
        sceneCol = draw_unlit_wick(sceneCol, suv, vec2(0.1282, 0.2860), unlit);
        sceneCol = draw_unlit_wick(sceneCol, suv, vec2(0.8656, 0.2890), unlit);
    }

    // 12. Candle flames
    if (uCandleStrength > 0.01) {
        vec3 flames = candle_flame(suv, vec2(0.1282, 0.2860), 1.08, 0.4, t);
        flames += candle_flame(suv, vec2(0.8656, 0.2890), 1.08, 2.7, t);
        flames += candle_flame(suv, vec2(0.2890, 0.7525), 0.72, 4.1, t);
        flames += candle_flame(suv, vec2(0.7170, 0.7485), 0.72, 5.5, t);
        sceneCol += flames * uCandleStrength * 0.85;
    }

    // 13. Clock strike: a golden wave spreading from the dial
    if (uChime > 0.003) {
        float dr = length((suv - vec2(0.4994, 0.2936)) * vec2(uAspect, 1.0));
        float wave = exp(-pow((dr - 0.075 - uChimeAge * 0.42) * 26.0, 2.0)) * smoothstep(1.15, 0.0, uChimeAge);
        sceneCol += vec3(1.0, 0.78, 0.36) * (exp(-max(dr - 0.055, 0.0) * 17.0) * 0.34 * uChime + wave * 0.20);
    }

    // 14. Light cinematic vignette
    vec2 vg = suv - 0.5;
    sceneCol *= 1.0 - 0.20 * smoothstep(0.28, 0.80, dot(vg, vg) * 1.9);
    sceneCol += (hash21(gl_FragCoord.xy + fract(t) * 61.0) - 0.5) / 255.0;
    fragColor = vec4(clamp(sceneCol, 0.0, 1.0), 1.0);
}
""").encode("utf-8")

WEATHER_FG_FRAGMENT_SHADER = ("""#version 150 core
in vec2 vUv;
in vec2 vSceneUv;
uniform sampler2D uSkyMask;
uniform float uTime;
uniform float uAspect;
uniform float uRainAmount;
uniform float uSnowAmount;
uniform float uFogAmount;
uniform sampler2D uFogMask;    // the sky mask, very soft: fog has no edges, and no ghosts when a guard moves
uniform float uWind;
uniform float uCold;
uniform float uSunny;
uniform float uDaylight;
uniform float uLightningFlash;
uniform vec3 uFogColor;
out vec4 fragColor;

""" + _NOISE + """
float gust(float t) {
    return 0.55 + 0.45 * sin(t * 0.31) * sin(t * 0.173 + 1.3);
}

// Integer hash: stays random even after running for hours (the flakes never line up)
vec3 cell_rand(vec2 id, float seed) {
    uvec3 k = uvec3(ivec3(ivec2(id), int(seed)) + 1048576);
    uint h = (k.x * 0x2C9277B5u) ^ (k.y * 0x5F356495u) ^ (k.z * 0x7A4D6E2Bu);
    uvec3 v = uvec3(h) + 0x61C2A94Du * uvec3(1u, 2u, 3u);
    v = (v ^ (v >> 15u)) * 0x4B39D1A7u;
    v = (v ^ (v >> 13u)) * 0x19E5F36Du;
    v ^= v >> 16u;
    return vec3(v >> 8u) / 16777216.0;
}

// Rain layer that thins with depth and slants with the wind
float rain_layer(vec2 uv, float cols, float len, float speed, float slant, float t, float seed) {
    vec2 p = vec2(uv.x * uAspect - uv.y * slant, uv.y);
    float gx = p.x * cols;
    float cid = floor(gx);
    float r0 = cell_rand(vec2(cid, 3.0), seed).x;
    float gy = p.y * len - t * speed * (0.85 + 0.3 * r0) + r0 * 37.0;
    float rnd = cell_rand(vec2(cid, floor(gy)), seed + 5.0).x;
    if (rnd < 0.60) {
        return 0.0;
    }
    float fy = fract(gy);
    float cx = 0.25 + 0.5 * fract(rnd * 13.7);
    float w = mix(0.05, 0.13, fy);
    return smoothstep(w, 0.0, abs(fract(gx) - cx)) * smoothstep(0.0, 0.75, fy) * smoothstep(1.0, 0.93, fy) * (0.35 + 0.65 * fract(rnd * 7.3));
}

float splash_layer(vec2 suv, float t) {
    // Crowns of drops splashing on the path (perspective cells)
    float depth = 1.0 / max(0.055, suv.y - 0.665);
    vec2 g = vec2((suv.x - 0.5) * depth * 7.0, depth * 3.6);
    vec2 id = floor(g);
    vec2 rnd = cell_rand(id, 200.0 + floor(t * 2.6 + hash21(id) * 5.0)).xy;
    float age = fract(t * 2.6 + hash21(id) * 5.0);
    vec2 q = fract(g) - 0.25 - 0.5 * rnd;
    q.y = -q.y;
    float rad = 0.05 + 0.17 * age;
    float crown = smoothstep(0.045, 0.0, abs(length(q * vec2(1.0, 1.7)) - rad)) * step(-0.02, q.y);
    return crown * (1.0 - age) * step(0.45, rnd.x) * smoothstep(0.74, 0.80, suv.y);
}

// Snow at one depth: every flake falls at its own speed with its own sway.
// scale: cell/screen height, size: flake radius (screen height), soft: defocus
float snow_layer(vec2 uv, float scale, float size, float soft, float speed, float drift, float density, float t, float seed) {
    vec2 p = uv * vec2(uAspect, 1.0) * scale;
    p.x -= drift * scale * t;
    // Air current: neighbouring flakes drift together, but irregularly
    p.x += (vnoise(vec2(uv.y * 2.3 - t * 0.13, uv.x * 2.0 + seed)) - 0.5) * scale * 0.075;
    float col = floor(p.x);
    float acc = 0.0;
    // A flake reaches less than half a size out of its cell: the two nearest neighbours each way are enough
    float sideX = fract(p.x) < 0.5 ? -1.0 : 1.0;
    for (int i = 0; i < 2; i++) {
        float cx = col + float(i) * sideX;
        vec3 lane = cell_rand(vec2(cx, 7.0), seed);
        float y = p.y - t * speed * scale * (0.72 + 0.56 * lane.x) + lane.y * 53.0;
        float row = floor(y);
        float sideY = fract(y) < 0.5 ? -1.0 : 1.0;
        for (int j = 0; j < 2; j++) {
            float ry = row + float(j) * sideY;
            vec3 r = cell_rand(vec2(cx, ry), seed + 31.0);
            if (r.x > density) {
                continue;
            }
            vec3 q = cell_rand(vec2(cx, ry), seed + 77.0);
            float sway = sin(t * (0.5 + 0.9 * q.x) + q.y * 6.283) * 0.22 + sin(t * (1.3 + q.z) + q.x * 6.283) * 0.07;
            vec2 d = vec2(p.x - cx - r.y - sway, y - ry - r.z) / scale;
            float rad = size * (0.45 + 0.95 * q.z * q.z);
            if (dot(d, d) > rad * rad * 6.0) {
                continue;
            }
            // Snowflake clump: not perfectly round, an irregular edge that turns slowly
            float ang = atan(d.y, d.x) + t * (q.x - 0.5) * 1.2;
            float edge = 1.0 + (0.16 * sin(ang * 2.0 + q.y * 9.0) + 0.10 * sin(ang * 5.0 + q.z * 9.0)) * (1.0 - soft);
            d.y *= 0.90;
            float e = length(d) / (rad * edge);
            acc += smoothstep(1.0 + 0.55 * soft, 0.75 - 0.75 * soft, e) * (0.40 + 0.60 * q.y);
        }
    }
    return acc;
}

float breath_puff(vec2 suv, vec2 mouth, float dir, float t, float ph) {
    float cyc = fract(t * 0.27 + ph);
    float age = cyc / 0.62;
    if (age > 1.0) {
        return 0.0;
    }
    vec2 c = mouth + vec2(dir * 0.040 * sqrt(age), 0.006 * age - 0.020 * age * age);
    float rad = 0.008 + 0.034 * age;
    vec2 d = (suv - c) * vec2(uAspect, 1.0) / rad;
    float n = fbm(suv * vec2(uAspect, 1.0) * 42.0 - vec2(dir * t * 0.5, -t * 0.25) + ph * 7.0);
    return exp(-dot(d, d) * 1.5) * smoothstep(0.22, 0.72, n) * smoothstep(0.0, 0.12, age) * (1.0 - age);
}

void add(inout vec3 acc, inout float alpha, vec3 col, float a) {
    a = clamp(a, 0.0, 1.0);
    acc = acc * (1.0 - a) + col * a;
    alpha = alpha * (1.0 - a) + a;
}

void main() {
    vec2 suv = clamp(vSceneUv, 0.0, 1.0);
    float t = uTime;
    vec3 accum = vec3(0.0);
    float alpha = 0.0;
    float g = gust(t) * uWind;

    // 1. Layered fog clinging to the ground; in dense fog it climbs as well
    if (uFogAmount > 0.01) {
        float dense = smoothstep(0.45, 0.9, uFogAmount);
        float band = smoothstep(mix(0.42, 0.02, dense), mix(0.74, 0.62, dense), suv.y) * smoothstep(1.10, mix(0.70, 0.86, dense), suv.y);
        vec2 q = vec2(suv.x * uAspect, suv.y);
        vec2 w = vec2(vnoise(q * 3.0 + t * 0.05), vnoise(q * 3.0 + 7.0 - t * 0.04)) - 0.5;
        float m1 = fbm(q * vec2(1.7, 5.2) + w * 0.9 - vec2(t * 0.034, 0.0));
        float m2 = fbm(q * vec2(3.1, 8.5) - w * 0.7 + vec2(t * 0.026, 3.1));
        float fog = smoothstep(0.22, 0.86, m1 * 0.62 + m2 * 0.44) * band * (0.20 + uFogAmount * 0.92);
        float haze = dense * (0.20 + 0.42 * texture(uFogMask, suv).r * smoothstep(-0.10, 0.55, suv.y));
        add(accum, alpha, uFogColor, haze * smoothstep(0.98, 0.60, suv.y));
        add(accum, alpha, uFogColor, min(fog, 0.86));
    }

    // 2. Rain
    if (uRainAmount > 0.01) {
        float sl = 0.10 + 0.34 * g;
        float r = rain_layer(suv, 210.0, 5.5, 9.0, sl * 0.8, t, 3.0) * 0.30;
        r += rain_layer(suv, 120.0, 3.6, 8.2, sl * 0.9, t, 11.0) * 0.45;
        r += rain_layer(suv, 62.0, 2.3, 7.4, sl, t, 23.0) * 0.62;
        r += rain_layer(suv, 24.0, 1.35, 6.4, sl * 1.15, t, 41.0) * 0.34;
        float sheet = fbm(vec2(suv.x * 2.6 - t * 0.35 * (0.4 + g), suv.y * 1.1 - t * 0.5));
        vec3 rc = mix(vec3(0.62, 0.70, 0.95), vec3(0.86, 0.92, 1.0), max(uDaylight, uLightningFlash));
        add(accum, alpha, rc, smoothstep(0.45, 0.85, sheet) * 0.10 * uRainAmount);
        add(accum, alpha, rc, r * uRainAmount * (0.42 + 0.25 * sheet));
        // Splashes on hats, shoulders and ledges of the tower
        vec2 off = vec2(0.0, 0.0045);
        float above = texture(uSkyMask, suv + off).b * (1.0 - texture(uSkyMask, suv).b);
        vec2 sc = floor(suv * vec2(uAspect, 1.0) * 230.0);
        float beat = t * 7.0 + hash21(sc) * 9.0;
        vec2 cellp = fract(suv * vec2(uAspect, 1.0) * 230.0) - 0.5;
        float pop = step(0.84, cell_rand(sc, floor(beat)).x) * smoothstep(0.48, 0.10, length(cellp)) * (1.0 - fract(beat));
        add(accum, alpha, vec3(0.88, 0.94, 1.0), above * pop * 0.80 * uRainAmount);
        add(accum, alpha, vec3(0.84, 0.92, 1.0), splash_layer(suv, t) * 0.60 * uRainAmount
            * smoothstep(0.03, -0.02, abs(suv.x - 0.5) - mix(0.052, 0.305, clamp((suv.y - 0.725) / 0.275, 0.0, 1.0))));
    }

    // 3. Snow: from fine dust at the back to large flakes in front
    if (uSnowAmount > 0.01) {
        // Dense faint dust far away, the main snow in the middle, sparse and defocused large flakes in front
        float dr = 0.010 + 0.030 * uWind;
        float far = snow_layer(suv, 52.0, 0.0015, 0.55, 0.050, dr, 0.80, t, 3.0) * 0.46;
        far += snow_layer(suv, 38.0, 0.0021, 0.50, 0.068, dr * 1.2, 0.78, t, 17.0) * 0.60;
        float mid = snow_layer(suv, 26.0, 0.0031, 0.45, 0.094, dr * 1.5, 0.68, t, 29.0) * 0.78;
        mid += snow_layer(suv, 16.0, 0.0044, 0.42, 0.128, dr * 1.9, 0.55, t, 51.0) * 0.86;
        float near = snow_layer(suv, 8.5, 0.0072, 0.70, 0.180, dr * 2.5, 0.40, t, 71.0) * 0.58;
        near += snow_layer(suv, 3.8, 0.0160, 1.00, 0.270, dr * 3.4, 0.32, t, 97.0) * 0.22;
        // The curtain of snow thickens and thins from place to place
        float veil = fbm(vec2(suv.x * 1.8 - t * 0.035, suv.y * 1.3 - t * 0.060));
        float thick = 0.55 + 0.75 * smoothstep(0.25, 0.70, veil);
        vec3 sc = mix(vec3(0.74, 0.79, 0.93), vec3(1.0), uDaylight);
        // Flakes passing the candlelight turn warm
        float warm = exp(-length((suv - vec2(0.129, 0.250)) * vec2(uAspect, 1.0)) * 9.0) + exp(-length((suv - vec2(0.862, 0.252)) * vec2(uAspect, 1.0)) * 9.0);
        vec3 lit = sc + vec3(0.55, 0.26, 0.02) * warm * (1.0 - uDaylight);
        add(accum, alpha, sc, smoothstep(0.35, 0.80, veil) * 0.10 * uSnowAmount);
        add(accum, alpha, lit, min(far * thick, 0.7) * uSnowAmount);
        add(accum, alpha, lit, min(mid * (0.75 + 0.25 * thick), 0.92) * uSnowAmount);
        add(accum, alpha, lit, min(near, 0.75) * uSnowAmount);
    }

    // 4. The guards' breath steaming in the cold
    if (uCold > 0.02) {
        float b = breath_puff(suv, vec2(0.2125, 0.4400), 1.0, t, 0.0) + breath_puff(suv, vec2(0.7905, 0.4390), -1.0, t, 0.46);
        add(accum, alpha, vec3(0.86, 0.91, 1.0), b * 0.95 * uCold);
    }

    // 5. Pollen/fairy dust floating in the light in sunny weather
    if (uSunny > 0.02) {
        float m = 0.0;
        for (int k = 0; k < 3; k++) {
            float fk = float(k);
            float cells = 7.0 + 5.0 * fk;
            vec2 p = suv * vec2(uAspect, 1.0) * cells + vec2(t * (0.05 + 0.02 * fk), sin(t * 0.23 + fk + suv.x * 5.0) * 0.25 + t * 0.03);
            vec2 id = floor(p);
            vec2 rnd = hash22(id + fk * 13.0);
            if (rnd.x > 0.80) {
                vec2 q = fract(p) - 0.25 - 0.5 * rnd.yx;
                m += exp(-dot(q, q) * mix(900.0, 2600.0, rnd.y)) * (0.35 + 0.65 * pow(0.5 + 0.5 * sin(t * (0.6 + rnd.y) + rnd.x * 60.0), 2.0));
            }
        }
        accum += vec3(1.0, 0.90, 0.62) * m * 0.55 * uSunny * smoothstep(0.30, 0.62, suv.y);
    }

    accum += vec3(0.78, 0.86, 1.0) * uLightningFlash * 0.05;
    fragColor = vec4(accum, clamp(alpha, 0.0, 0.94));
}
""").encode("utf-8")

RABBIT_FRAGMENT_SHADER = ("""#version 150 core
in vec2 vUv;
in vec2 vScreenUv;
uniform sampler2D uMask;
uniform int uUseMask;
uniform float uTime;
uniform vec4 uBox;        // xmin, ymin, xmax, ymax (rabbit units)
uniform float uPix;       // rabbit units per pixel
uniform float uYaw;
uniform float uLean;
uniform float uStride;
uniform float uRunAmt;
uniform float uHop;
uniform float uSquash;
uniform float uEarBack;
uniform vec3 uHandR;
uniform vec3 uHandL;
uniform float uWatch;
uniform float uClipY;
uniform float uAlpha;
uniform float uBlink;
uniform vec3 uKeyDir;
uniform vec3 uKeyCol;
uniform vec3 uSkyCol;
uniform vec3 uRimCol;
uniform vec4 uHaze;         // rgb: ambient fog, a: amount
uniform float uEyeGlow;
uniform float uBound;      // 1: the hind legs push together (a bound)
uniform vec2 uHead;        // head: left-right, up-down
uniform float uSnowCover;
uniform float uWetness;
out vec4 fragColor;

""" + _NOISE + """
mat2 rot(float a) {
    float c = cos(a);
    float s = sin(a);
    return mat2(c, -s, s, c);
}

float smin(float a, float b, float k) {
    float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
    return mix(b, a, h) - k * h * (1.0 - h);
}

float ell(vec3 p, vec3 r) {
    float k0 = length(p / r);
    float k1 = length(p / (r * r));
    return k0 * (k0 - 1.0) / max(k1, 1e-4);
}

float cap(vec3 p, vec3 a, vec3 b, float ra, float rb) {
    vec3 pa = p - a;
    vec3 ba = b - a;
    float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0);
    return length(pa - ba * h) - mix(ra, rb, h);
}

vec2 un(vec2 a, vec2 b) {
    return a.x < b.x ? a : b;
}

// Materials: 1 fur, 2 waistcoat, 3 gold, 4 eye, 5 nose/inner ear, 6 collar, 7 bow tie, 8 watch face
vec2 scene(vec3 p) {
    p.y -= uHop;
    p.y /= uSquash;
    p.xz *= inversesqrt(uSquash) * uSquash;
    // leaning forward (around the hip)
    vec3 u = p;
    u.y -= 0.34;
    u.yz = rot(uLean * smoothstep(-0.1, 0.4, u.y)) * u.yz;
    u.y += 0.34;

    float sw = sin(uStride);
    float cw = cos(uStride);
    vec2 res = vec2(1e3, 0.0);

    // Body + head (fur): slim, upright, real rabbit proportions
    float body = smin(ell(u - vec3(0.0, 0.73, 0.0), vec3(0.150, 0.205, 0.130)),
                      ell(u - vec3(0.0, 0.47, -0.015), vec3(0.160, 0.200, 0.150)), 0.10);
    vec3 hp = u - vec3(0.0, 1.13, 0.045);
    hp.xz = rot(-uHead.x) * hp.xz;
    hp.yz = rot(-uHead.y) * hp.yz;
    vec3 ax = vec3(abs(hp.x), hp.yz);
    float sniff = 0.007 * sin(uTime * 21.0) * smoothstep(0.2, 0.9, sin(uTime * 1.9));
    float head = ell(hp, vec3(0.142, 0.145, 0.168));
    head = smin(head, ell(hp - vec3(0.0, -0.045 + sniff, 0.145), vec3(0.082, 0.076, 0.108)), 0.08);
    head = smin(head, ell(ax - vec3(0.062, -0.055, 0.075), vec3(0.074, 0.074, 0.090)), 0.06);
    float neck = cap(u, vec3(0.0, 0.84, 0.0), vec3(0.0, 1.05, 0.02), 0.080, 0.075);
    float fur = smin(head, neck, 0.06);

    // Ears: long and thin, one slightly folded
    for (int i = 0; i < 2; i++) {
        float s = i == 0 ? -1.0 : 1.0;
        vec3 e = hp - vec3(s * 0.052, 0.095, -0.035);
        e.xy = rot(s * (0.15 + 0.04 * sin(uTime * 1.7 + s))) * e.xy;
        float bend = uEarBack * (0.55 + 0.9 * clamp(e.y, 0.0, 0.7)) + 0.07 * sin(uTime * 2.3 + s * 2.0) * clamp(e.y * 2.0, 0.0, 1.0);
        bend += (i == 0 ? 0.55 : 0.0) * smoothstep(0.30, 0.62, e.y);
        e.yz = rot(-bend) * e.yz;
        e.xz = rot(s * 0.62) * e.xz;   // the cups open sideways: they look wide from the side too
        float ear = ell(e - vec3(0.0, 0.31, 0.0), vec3(0.078, 0.320, 0.036));
        fur = smin(fur, ear, 0.040);
        res = un(res, vec2(ell(e - vec3(0.0, 0.30, 0.026), vec3(0.046, 0.25, 0.016)), 5.0));
    }

    // Tail
    fur = min(fur, length(u - vec3(0.0, 0.40, -0.185)) - 0.070);

    // Legs
    for (int i = 0; i < 2; i++) {
        float s = i == 0 ? -1.0 : 1.0;
        float ph = mix(s * sw, sin(uStride + s * 0.20), uBound);
        float lift = max(0.0, mix(s * cw, cos(uStride + s * 0.20), uBound));
        vec3 hip = vec3(s * 0.082, 0.42, -0.01);
        vec3 foot = vec3(s * 0.090, 0.045 + uRunAmt * 0.19 * lift, 0.0 + uRunAmt * 0.33 * ph);
        vec3 knee = mix(hip, foot, 0.48) + vec3(0.0, 0.02, 0.105);
        float leg = smin(cap(p, hip, knee, 0.098, 0.060), cap(p, knee, foot, 0.058, 0.036), 0.04);
        vec3 fp = p - foot - vec3(0.0, 0.0, 0.075);
        fp.yz = rot(uRunAmt * 0.65 * ph) * fp.yz;
        leg = smin(leg, ell(fp, vec3(0.050, 0.040, 0.145)), 0.03);
        fur = smin(fur, leg, 0.04);
    }

    // Arms
    vec3 shR = vec3(-0.135, 0.82, 0.0);
    vec3 shL = vec3(0.135, 0.82, 0.0);
    vec3 elR = mix(shR, uHandR, 0.5) + vec3(-0.06, -0.07, -0.05);
    vec3 elL = mix(shL, uHandL, 0.5) + vec3(0.06, -0.07, -0.05);
    float sleeve = min(cap(u, shR, elR, 0.066, 0.050), cap(u, shL, elL, 0.066, 0.050));
    sleeve = min(sleeve, min(cap(u, elR, mix(elR, uHandR, 0.62), 0.050, 0.050), cap(u, elL, mix(elL, uHandL, 0.62), 0.050, 0.050)));
    float fore = min(cap(u, elR, uHandR, 0.036, 0.034), cap(u, elL, uHandL, 0.036, 0.034));
    fore = min(fore, min(length(u - uHandR) - 0.046, length(u - uHandL) - 0.046));
    fur = smin(fur, fore, 0.02);
    res = un(res, vec2(fur, 1.0));

    // Tailcoat: dark velvet around the body, V-cut in front, long tails flying behind
    float coat = body - 0.024;
    coat = max(coat, max(0.42 - u.y, u.y - 0.93));
    if (u.z > 0.0) {
        coat = max(coat, ((u.y - 0.70) - abs(u.x) * 2.6) * 0.34);
    }
    for (int i = 0; i < 2; i++) {
        float s = i == 0 ? -1.0 : 1.0;
        vec3 c = u - vec3(s * 0.070, 0.50, -0.125);
        c.yz = rot(-(0.16 + uRunAmt * (0.75 + 0.18 * sin(uStride * 2.0 + s)) + 0.05 * sin(uTime * 1.6 + s))) * c.yz;
        coat = smin(coat, ell(c - vec3(0.0, -0.19, 0.0), vec3(0.082, 0.235, 0.030)), 0.045);
    }
    // Stand-up collar
    float ring = max(abs(length(u.xz * vec2(1.0, 1.1)) - 0.105) - 0.012, abs(u.y - 0.945 - 0.10 * abs(u.x)) - 0.055);
    ring = max(ring, u.z - 0.045);
    coat = min(min(coat, sleeve), ring);
    res = un(res, vec2(coat, 2.0));
    res = un(res, vec2(body, 6.0));

    // Buttons and bow tie
    vec3 bt = u - vec3(0.0, 0.52, 0.168);
    bt.y -= clamp(floor(bt.y / 0.075 + 0.5), 0.0, 1.0) * 0.075;
    res = un(res, vec2(length(bt) - 0.015, 3.0));
    vec3 bw = u - vec3(0.0, 0.905, 0.112);
    float bow = ell(vec3(abs(bw.x) - 0.046, bw.y, bw.z), vec3(0.046, 0.034 * (0.45 + 9.0 * abs(bw.x)), 0.022));
    bow = min(bow * 0.7, length(bw) - 0.020);
    res = un(res, vec2(bow, 7.0));

    // Large dark eyes facing sideways, and the nose
    vec3 ey = ax - vec3(0.112, 0.024, 0.082);
    res = un(res, vec2(ell(ey, vec3(0.026, 0.034 * mix(1.0, 0.12, uBlink), 0.036)), 4.0));
    res = un(res, vec2(ell(hp - vec3(0.0, -0.022, 0.244), vec3(0.021, 0.014, 0.014)), 5.0));

    // Pocket watch in the left hand
    if (uWatch > 0.02) {
        vec3 wp = u - uHandL - vec3(0.0, 0.03, 0.09);
        float wd = max(length(wp.xy) - 0.088 * uWatch, abs(wp.z) - 0.022);
        res = un(res, vec2(wd - 0.008, 3.0));
        res = un(res, vec2(max(length(wp.xy) - 0.068 * uWatch, abs(wp.z - 0.024) - 0.008), 8.0));
        res = un(res, vec2(cap(u, uHandL + vec3(0.0, 0.11 * uWatch, 0.09), vec3(0.05, 0.56, 0.16), 0.009, 0.009), 3.0));
    }
    return res;
}

vec3 normal_at(vec3 p) {
    vec2 e = vec2(0.0035, 0.0);
    return normalize(vec3(scene(p + e.xyy).x - scene(p - e.xyy).x,
                          scene(p + e.yxy).x - scene(p - e.yxy).x,
                          scene(p + e.yyx).x - scene(p - e.yyx).x));
}

vec4 shade(vec2 q) {
    float tilt = 0.13;
    vec3 ro = vec3(q.x, q.y * cos(tilt), 2.2);
    vec3 rd = normalize(vec3(0.0, -sin(tilt), -cos(tilt)));
    ro -= rd * 0.0;
    ro.y += 2.2 * tan(tilt);
    float cy = cos(uYaw);
    float sy = sin(uYaw);
    mat3 R = mat3(cy, 0.0, sy, 0.0, 1.0, 0.0, -sy, 0.0, cy);
    vec3 o = R * ro;
    vec3 d = R * rd;

    float s = 0.6;
    float near = 1e3;
    vec2 h = vec2(1e3, 0.0);
    float nearS = s;
    for (int i = 0; i < 72; i++) {
        h = scene(o + d * s);
        if (h.x < near) {
            near = h.x;
            nearS = s;
        }
        if (h.x < 0.0015 || s > 4.2) {
            break;
        }
        s += h.x * 0.80;
    }

    // Shadow on the ground
    vec2 gq = vec2(q.x, (q.y + 0.01) / 0.24);
    float shadow = 0.50 * exp(-dot(gq, gq) * 9.0 / (1.0 + uHop * 3.0)) / (1.0 + uHop * 2.5);
    vec4 outc = vec4(0.0, 0.0, 0.02, 1.0) * shadow;

    float cover = clamp(0.5 - (near - 0.0015) / max(uPix, 1e-4), 0.0, 1.0);
    if (near < 0.0016) {
        cover = 1.0;
    }
    if (cover > 0.003) {
        vec3 p = o + d * nearS;
        float mat = scene(p).y;
        vec3 n = normal_at(p);
        vec3 nv = n * R;               // view space (R is orthonormal)
        vec3 pv = p;
        // Fibres stretched along the fur break up both colour and light
        float fuzz = fbm(vec2(pv.x * 46.0 + pv.z * 38.0, pv.y * 13.0));
        float under = smoothstep(0.55, -0.35, nv.y);
        vec3 alb = mix(vec3(0.80, 0.77, 0.72), vec3(0.50, 0.45, 0.42), under * 0.55) * (0.66 + 0.60 * fuzz);
        float gloss = 0.03;
        float shin = 10.0;
        if (mat < 1.5) {
            nv = normalize(nv + vec3(fuzz - 0.45, 0.0, 0.0) * 0.55);
        } else if (mat < 2.5) {
            // Night-burgundy velvet: shines at the edges, darkens in the middle
            float sheen = pow(1.0 - clamp(nv.z, 0.0, 1.0), 2.0);
            alb = mix(vec3(0.200, 0.030, 0.052), vec3(0.52, 0.11, 0.15), sheen);
            alb = mix(alb, vec3(0.62, 0.44, 0.18), smoothstep(0.010, 0.004, abs(pv.y - 0.425)) * 0.6);
            gloss = 0.06; shin = 14.0;
        } else if (mat < 3.5) {
            alb = vec3(0.72, 0.50, 0.20); gloss = 1.2; shin = 48.0;
        } else if (mat < 4.5) {
            alb = vec3(0.055, 0.018, 0.016); gloss = 1.9; shin = 80.0;
        } else if (mat < 5.5) {
            alb = vec3(0.50, 0.27, 0.27); gloss = 0.08;
        } else if (mat < 6.5) {
            alb = vec3(0.70, 0.67, 0.62);
        } else if (mat < 7.5) {
            alb = vec3(0.035, 0.040, 0.085); gloss = 0.40; shin = 30.0;
        } else {
            alb = vec3(0.92, 0.86, 0.70); gloss = 0.5;
        }
        alb *= 1.0 - 0.22 * uWetness;
        gloss += 0.20 * uWetness;
        float ao = clamp(0.30 + scene(p + n * 0.08).x * 7.0, 0.22, 1.0);
        float key = max(0.0, dot(nv, uKeyDir) * 0.78 + 0.22);
        float up = nv.y * 0.5 + 0.5;
        float fres = pow(1.0 - clamp(nv.z, 0.0, 1.0), 2.6);
        vec3 col = alb * (uKeyCol * key * key * 1.35 + uSkyCol * (0.20 + 0.55 * up)) * ao;
        vec3 hv = normalize(uKeyDir + vec3(0.0, 0.0, 1.0));
        col += uKeyCol * gloss * pow(max(dot(nv, hv), 0.0), shin);
        col += uRimCol * fres * (0.30 + 0.70 * up) * (mat < 1.5 ? 1.15 : 0.55);
        if (mat > 3.5 && mat < 4.5) {
            col += vec3(1.0, 0.50, 0.14) * uEyeGlow * (0.55 + 0.45 * nv.z);
        }
        // The scene's fog settles the figure into its surroundings; it thickens towards the feet
        col = mix(col, uHaze.rgb, uHaze.a * (0.55 + 0.75 * smoothstep(0.75, 0.0, q.y)) * (mat > 3.5 && mat < 4.5 ? 0.3 : 1.0));
        col = mix(col, uSkyCol * 1.15 + 0.22, uSnowCover * smoothstep(0.55, 0.85, nv.y) * 0.55);
        outc = vec4(col, 1.0) * cover + outc * (1.0 - cover);
    }
    // Coming out from behind the grass/bush: a jagged clipping line
    float jag = (vnoise(vec2(q.x * 21.0, 3.0)) - 0.35) * 0.26;
    // As it sinks into the grass its lower part fades softly in thin blades
    outc *= uClipY > -0.9 ? smoothstep(-0.02, 0.26, q.y - uClipY - 0.35 * jag) : smoothstep(-uPix, uPix, q.y - uClipY);
    outc *= uAlpha;
    if (uUseMask == 1) {
        outc *= texture(uMask, vScreenUv).a;
    }
    return outc;
}

void main() {
    // The figure is small: four samples per pixel keep the fur and edges smooth
    vec2 q = vec2(mix(uBox.x, uBox.z, vUv.x), mix(uBox.w, uBox.y, vUv.y));
    vec2 o = vec2(0.375, 0.125) * uPix;
    fragColor = 0.25 * (shade(q + o) + shade(q - o) + shade(q + vec2(-o.y, o.x)) + shade(q + vec2(o.y, -o.x)));
}
""").encode("utf-8")

# The cloth of the flag. Lengths are in flag heights: c.x runs along the flag from the pole, c.y down from its top edge
_CLOTH = """
uniform vec3 uPhase;      // of the three waves that run along the cloth
uniform float uGust;      // how strongly the wind blows
uniform float uLength;
// Towards the viewer: the cloth is held fast at the pole and swings more and more freely away from it
float cloth(vec2 c) {
    float u = max(c.x, 0.0);
    float loose = 1.0 - exp(-1.7 * u);
    float big = sin(5.6 * (u + 0.26 * c.y) - uPhase.x);
    float mid = sin(9.7 * (u - 0.15 * c.y) - uPhase.y);
    float small = sin(14.9 * (u + 0.42 * c.y) - uPhase.z);
    float drape = sin(7.0 * c.y + 5.0 * u) * u * exp(-3.2 * u);       // folds that hang from the two corners at the pole
    return loose * uGust * (0.145 * big + 0.042 * mid + 0.008 * small) + 0.05 * drape;
}
"""

FLAG_VERTEX_SHADER = ("""#version 150 core
in vec2 aPos;             // 0..1 across the flag, a little more at the free edges
uniform vec2 uViewSize;
uniform vec2 uOrigin;     // top corner at the pole, in pixels
uniform float uHeight;    // in pixels
out vec2 vCloth;
""" + _CLOTH + """
void main() {
    vec2 c = vec2(aPos.x * uLength, aPos.y);
    // Where the cloth runs towards or away from the viewer it looks shorter: add up the width of its folds from the pole on
    float x = min(c.x, 0.0);
    float z = 0.0;
    const int STEPS = 24;
    float d = max(c.x, 0.0) / float(STEPS);
    for (int i = 1; i <= STEPS; i++) {
        float next = cloth(vec2(d * float(i), c.y));
        x += sqrt(max(d * d - (next - z) * (next - z), 0.0));
        z = next;
    }
    // Seen from below, from the path: folds that come nearer move down; the free end sinks a little when the wind drops
    float y = c.y + 0.42 * (z - cloth(vec2(0.0, c.y))) + (0.075 - 0.045 * uGust) * x * x;
    vec2 p = (uOrigin + vec2(x, y) * uHeight) / uViewSize;
    gl_Position = vec4(p.x * 2.0 - 1.0, 1.0 - p.y * 2.0, 0.0, 1.0);
    vCloth = c;
}
""").encode("ascii")

FLAG_FRAGMENT_SHADER = ("""#version 150 core
in vec2 vCloth;
uniform sampler2D uTex;
uniform vec3 uTint;
uniform vec3 uLight;      // direction of the sun or moon: right, down, towards the viewer
uniform float uDaylight;
out vec4 fragColor;
""" + _CLOTH + """
void main() {
    vec2 c = vCloth;
    vec4 dye = texture(uTex, vec2(c.x / uLength, c.y));
    const float E = 0.012;
    float here = cloth(c);
    float right = cloth(c + vec2(E, 0.0));
    float left = cloth(c - vec2(E, 0.0));
    float below = cloth(c + vec2(0.0, E));
    vec3 n = normalize(vec3((left - right) / (2.0 * E), (here - below) / E, 1.0));
    float bend = (left + right - 2.0 * here) / (E * E);               // above 0 in the hollow of a fold
    float flat_light = uLight.z;
    float light = 0.36 + 0.60 * max(dot(n, uLight), 0.0) / flat_light;
    light *= 1.0 - 0.035 * clamp(bend, -1.5, 3.0);
    vec3 col = dye.rgb * light;
    // Thin cloth lets some light through where it turns away from the sun, and has a soft satin sheen where it faces it
    col += dye.rgb * dye.rgb * 0.16 * uDaylight * clamp(1.0 - dot(n, uLight) / flat_light, 0.0, 1.0);
    vec3 h = normalize(uLight + vec3(0.0, 0.0, 1.0));
    col += vec3(1.0, 0.98, 0.94) * 0.15 * pow(max(dot(n, h), 0.0), 26.0);
    // The hem: a double layer with a seam, on the three free edges
    vec2 rim = vec2(uLength - c.x, min(c.y, 1.0 - c.y));
    float edge = min(rim.x, rim.y);
    col *= 1.0 - 0.10 * smoothstep(0.034, 0.024, edge) - 0.09 * exp(-pow((edge - 0.030) / 0.006, 2.0));
    vec2 px = max(fwidth(c), vec2(1e-5));
    float a = dye.a * clamp(min(rim.x / px.x, rim.y / px.y) + 0.5, 0.0, 1.0);
    fragColor = vec4(clamp(col * uTint, 0.0, 1.0) * a, a);
}
""").encode("ascii")

HOLIDAY_FRAGMENT_SHADER = ("""#version 150 core
in vec2 vUv;
in vec2 vSceneUv;
uniform sampler2D uTex;
uniform sampler2D uSkyMask;
uniform float uTime;
uniform float uAspect;
uniform float uGlow;      // 1: bulb glow, 0: fireworks
uniform float uAlpha;
out vec4 fragColor;

float rnd(float n) {
    return fract(sin(n * 7.1937 + 1.3) * 9173.137);
}

// Fireworks: a rising spark, then arms that open in a sphere and droop with gravity
vec3 rocket(vec2 p, float t, float i) {
    float period = 3.1;
    float clock = t / period + i * 0.2;
    float n = floor(clock);
    float a = fract(clock) * period;
    if (n < 1.0) {
        return vec3(0.0);
    }
    float seed = mod(n * 7.0 + i * 31.0, 997.0);
    vec2 c = vec2(mix(0.17, 0.83, rnd(seed)) * uAspect, mix(0.09, 0.30, rnd(seed + 1.3)));
    float hue = rnd(seed + 2.7);
    vec3 tint = hue < 0.36 ? vec3(1.0, 0.70, 0.30) : hue < 0.56 ? vec3(1.0, 0.26, 0.20) : hue < 0.74 ? vec3(0.42, 0.62, 1.0)
              : hue < 0.88 ? vec3(0.45, 1.0, 0.55) : vec3(0.92, 0.55, 1.0);
    float rise = 0.85;
    if (a < rise) {
        float u = a / rise;
        vec2 head = vec2(c.x + (1.0 - u) * 0.02 * (rnd(seed + 4.0) - 0.5), mix(0.72, c.y, 1.0 - (1.0 - u) * (1.0 - u)));
        vec2 d = p - head;
        float tail = smoothstep(0.075, 0.0, d.y) * step(0.0, d.y);
        return vec3(1.0, 0.78, 0.46) * (exp(-abs(d.x) * 1100.0) * tail * 0.45 + exp(-dot(d, d) * 160000.0)) * (1.0 - 0.5 * u);
    }
    float b = a - rise;
    float life = period - rise;
    float size = mix(0.11, 0.19, rnd(seed + 5.1));
    vec2 d0 = p - c;
    float r2 = dot(d0, d0);
    vec3 col = tint * exp(-sqrt(r2) * 9.0) * (0.55 * exp(-b * 6.0) + 0.045 * exp(-b * 1.6));   // the flash that lights the sky
    if (r2 > (size + 0.09) * (size + 0.09)) {
        return col;
    }
    float fade = pow(max(0.0, 1.0 - b / life), 1.7);
    float past = max(0.0, b - 0.16 - 0.10 * b);
    float grow = size * (1.0 - exp(-2.6 * b));
    float grow0 = size * (1.0 - exp(-2.6 * past));
    for (int k = 0; k < 72; k++) {
        float fk = float(k);
        float z = 1.0 - 2.0 * (fk + 0.5) / 72.0;
        float ang = fk * 2.39996 + seed;
        float w = sqrt(1.0 - z * z) * (0.90 + 0.16 * rnd(fk + seed));
        vec2 dir = vec2(cos(ang) * w, z * 0.98);
        vec2 q1 = dir * grow + vec2(0.0, 0.020 * b * b);
        vec2 q0 = dir * grow0 + vec2(0.0, 0.020 * past * past);
        vec2 s = q1 - q0;
        float h = clamp(dot(d0 - q0, s) / max(dot(s, s), 1e-7), 0.0, 1.0);
        vec2 e = d0 - q0 - s * h;
        float ee = dot(e, e);
        if (ee < 0.0004) {
            float spark = 0.65 + 0.35 * sin(t * (17.0 + 9.0 * rnd(fk)) + fk * 5.0);
            float line = exp(-ee * 900000.0) * (0.18 + 0.82 * h * h);
            float tip = exp(-dot(d0 - q1, d0 - q1) * 420000.0);
            col += (tint * (line * 0.85 + exp(-ee * 45000.0) * 0.10 * h) + mix(tint, vec3(1.0, 0.95, 0.85), 0.65) * tip * spark) * fade;
        }
    }
    return col;
}

void main() {
    if (uGlow > 0.5) {
        vec4 g = texture(uTex, vUv);
        float tw = 0.86 + 0.14 * sin(uTime * (0.9 + 1.3 * g.a) + g.a * 47.0);
        fragColor = vec4(g.rgb * tw * uAlpha, 0.0);
        return;
    }
    vec2 p = vSceneUv * vec2(uAspect, 1.0);
    vec3 col = vec3(0.0);
    for (int i = 0; i < 5; i++) {
        col += rocket(p, uTime, float(i));
    }
    col = 1.0 - exp(-1.5 * col);
    fragColor = vec4(col * uAlpha * mix(0.10, 1.0, texture(uSkyMask, vSceneUv).r), 0.0);
}
""").encode("utf-8")
