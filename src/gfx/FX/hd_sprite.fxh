# HD UI Text: sharper magnification for UI sprites (icons, frames, buttons).
# The vanilla shaders stretch 1x textures with a bilinear filter on straight alpha, which blurs edges and mixes the
# colour hidden in transparent texels into outlines. Here slanted edges use a direction-adaptive kernel (EASU of
# AMD FidelityFX Super Resolution 1, MIT licence), straight lines and corners a cubic one; the result is sharpened
# against a local average and limited to the four nearest texels, all on premultiplied colour.
# Sprites that are not magnified are left exactly as they were.
# Icons that carry a picture of twice the size (made by tools/hdicons.py) are drawn from that one instead, see HdHidden.
# The part between the two HD_SPRITE_CORE lines also goes into text.fxh (tools/hdshader.py), for the icons inside texts.
PixelShader =
{
	Code
	[[
	#ifndef HD_SPRITE_CORE
	#define HD_SPRITE_CORE
	#ifdef PDX_DIRECTX_11
		static const float HD_SPRITE_SHARPNESS = 0.35;
		static const float HD_SPRITE_CUBIC = 0.5;

		float4 HdTexel( in sampler2D Tex, int2 vPos, int2 vLo, int2 vHi )
		{
			float4 c = Tex._Texture.Load( int3( clamp( vPos, vLo, vHi ), 0 ) );
			return float4( c.rgb * c.a, c.a );
		}

		float HdLuma( float4 c )
		{
			return dot( c, float4( 0.5, 1.0, 0.5, 0.7 ) );
		}

		//   a
		// b c d
		//   e
		void HdDirection( inout float3 vDir, inout float3 vTensor, float w, float a, float b, float c, float d, float e )
		{
			float2 vGrad = float2( d - b, e - a );
			float2 vMax = float2( max( abs( d - c ), abs( c - b ) ), max( abs( e - c ), abs( c - a ) ) );
			float2 q = saturate( abs( vGrad ) / max( vMax, 0.05 ) );
			vDir += float3( vGrad, dot( q, q ) ) * w;
			vTensor += float3( vGrad * vGrad, vGrad.x * vGrad.y ) * w;
		}

		// range of the unmultiplied colours that are really there
		void HdColourRange( float4 c, inout float3 vLow, inout float3 vHigh )
		{
			if ( c.a > 0.02 )
			{
				vLow = min( vLow, c.rgb / c.a );
				vHigh = max( vHigh, c.rgb / c.a );
			}
		}

		void HdTap( inout float4 vSum, inout float vWeight, float2 vOff, float2 vDir, float2 vLen, float vLob, float vClip, float4 c )
		{
			float2 v = float2( dot( vOff, vDir ), dot( vOff, float2( -vDir.y, vDir.x ) ) ) * vLen;
			float d2 = min( dot( v, v ), vClip );
			float wb = 0.4 * d2 - 1.0;
			float wa = vLob * d2 - 1.0;
			float w = ( 1.5625 * wb * wb - 0.5625 ) * wa * wa;
			vSum += c * w;
			vWeight += w;
		}

		// the texels a sprite may use: the whole texture, or the current frame of a horizontal sprite sheet
		void HdBounds( float2 vSize, float2 vUV, float2 vLocal, float2 vFrame, out int2 vLo, out int2 vHi )
		{
			vLo = int2( 0, 0 );
			vHi = int2( vSize ) - 1;
			float nFrames = round( 1.0 / max( vFrame.x, 0.001 ) );
			if ( nFrames > 1.5 && abs( nFrames * vFrame.x - 1.0 ) < 0.02 && abs( vFrame.y - 1.0 ) < 0.02 )
			{
				float vWidth = vSize.x / nFrames;
				float vIndex = round( ( vUV.x - vLocal.x * vFrame.x ) * nFrames );
				vLo.x = int( vIndex * vWidth + 0.5 );
				vHi.x = int( ( vIndex + 1.0 ) * vWidth + 0.5 ) - 1;
			}
		}

	#endif

		// vLocal: 0 at the left/top of the quad, 1 elsewhere; tells which frame of a sprite sheet is being drawn
		// bSkip: the caller does not need the result
		float4 HdSpriteUnless( in sampler2D Tex, float2 vUV, float2 vLocal, bool bSkip )
		{
			float4 vPlain = tex2D( Tex, vUV );
	#ifdef PDX_DIRECTX_11
			float2 vSize;
			Tex._Texture.GetDimensions( vSize.x, vSize.y );
			float2 vDx = ddx( vUV );
			float2 vDy = ddy( vUV );
			float2 vFrame = ( abs( vDx ) + abs( vDy ) ) / max( abs( ddx( vLocal ) ) + abs( ddy( vLocal ) ), 0.0000001 );
			vDx *= vSize;
			vDy *= vSize;
			float vRate = sqrt( max( dot( vDx, vDx ), dot( vDy, vDy ) ) );		// texels per pixel
			if ( bSkip || vRate > 0.98 || vRate < 0.12 )
				return vPlain;

			int2 vLo;
			int2 vHi;
			HdBounds( vSize, vUV, vLocal, vFrame, vLo, vHi );

			float2 vPos = vUV * vSize - 0.5;
			int2 p = int2( floor( vPos ) );
			float2 f = vPos - floor( vPos );

			//  a b c d
			//  e f g h
			//  i j k l
			//  m n o q
			float4 tA = HdTexel( Tex, p + int2( -1, -1 ), vLo, vHi );
			float4 tB = HdTexel( Tex, p + int2(  0, -1 ), vLo, vHi );
			float4 tC = HdTexel( Tex, p + int2(  1, -1 ), vLo, vHi );
			float4 tD = HdTexel( Tex, p + int2(  2, -1 ), vLo, vHi );
			float4 tE = HdTexel( Tex, p + int2( -1,  0 ), vLo, vHi );
			float4 tF = HdTexel( Tex, p + int2(  0,  0 ), vLo, vHi );
			float4 tG = HdTexel( Tex, p + int2(  1,  0 ), vLo, vHi );
			float4 tH = HdTexel( Tex, p + int2(  2,  0 ), vLo, vHi );
			float4 tI = HdTexel( Tex, p + int2( -1,  1 ), vLo, vHi );
			float4 tJ = HdTexel( Tex, p + int2(  0,  1 ), vLo, vHi );
			float4 tK = HdTexel( Tex, p + int2(  1,  1 ), vLo, vHi );
			float4 tL = HdTexel( Tex, p + int2(  2,  1 ), vLo, vHi );
			float4 tM = HdTexel( Tex, p + int2( -1,  2 ), vLo, vHi );
			float4 tN = HdTexel( Tex, p + int2(  0,  2 ), vLo, vHi );
			float4 tO = HdTexel( Tex, p + int2(  1,  2 ), vLo, vHi );
			float4 tQ = HdTexel( Tex, p + int2(  2,  2 ), vLo, vHi );

			float lF = HdLuma( tF );
			float lG = HdLuma( tG );
			float lJ = HdLuma( tJ );
			float lK = HdLuma( tK );
			float3 vDir = float3( 0, 0, 0 );
			float3 vTensor = float3( 0, 0, 0 );
			HdDirection( vDir, vTensor, ( 1 - f.x ) * ( 1 - f.y ), HdLuma( tB ), HdLuma( tE ), lF, lG, lJ );
			HdDirection( vDir, vTensor, f.x * ( 1 - f.y ), HdLuma( tC ), lF, lG, HdLuma( tH ), lK );
			HdDirection( vDir, vTensor, ( 1 - f.x ) * f.y, lF, HdLuma( tI ), lJ, lK, HdLuma( tN ) );
			HdDirection( vDir, vTensor, f.x * f.y, lG, lJ, lK, HdLuma( tL ), HdLuma( tO ) );

			float vNorm = dot( vDir.xy, vDir.xy );
			float2 d = vNorm < 0.00003 ? float2( 1, 0 ) : vDir.xy * rsqrt( max( vNorm, 0.00003 ) );
			float vCoherence = sqrt( ( vTensor.x - vTensor.y ) * ( vTensor.x - vTensor.y ) + 4.0 * vTensor.z * vTensor.z ) / max( vTensor.x + vTensor.y, 0.000001 );
			vCoherence = smoothstep( 0.7, 0.98, vCoherence );						// 1 = one clear edge, 0 = corner
			float vEdge = vDir.z * 0.5;
			vEdge *= vEdge * vCoherence;
			float vStretch = 1.0 / max( abs( d.x ), abs( d.y ) );
			float2 vLen = float2( 1.0 + ( vStretch - 1.0 ) * vEdge, 1.0 - 0.5 * vEdge );
			float vLob = 0.5 - 0.29 * vEdge;
			float vClip = 1.0 / vLob;
			float4 vSum = float4( 0, 0, 0, 0 );
			float vWeight = 0;
			HdTap( vSum, vWeight, float2(  0, -1 ) - f, d, vLen, vLob, vClip, tB );
			HdTap( vSum, vWeight, float2(  1, -1 ) - f, d, vLen, vLob, vClip, tC );
			HdTap( vSum, vWeight, float2( -1,  0 ) - f, d, vLen, vLob, vClip, tE );
			HdTap( vSum, vWeight, float2(  0,  0 ) - f, d, vLen, vLob, vClip, tF );
			HdTap( vSum, vWeight, float2(  1,  0 ) - f, d, vLen, vLob, vClip, tG );
			HdTap( vSum, vWeight, float2(  2,  0 ) - f, d, vLen, vLob, vClip, tH );
			HdTap( vSum, vWeight, float2( -1,  1 ) - f, d, vLen, vLob, vClip, tI );
			HdTap( vSum, vWeight, float2(  0,  1 ) - f, d, vLen, vLob, vClip, tJ );
			HdTap( vSum, vWeight, float2(  1,  1 ) - f, d, vLen, vLob, vClip, tK );
			HdTap( vSum, vWeight, float2(  2,  1 ) - f, d, vLen, vLob, vClip, tL );
			HdTap( vSum, vWeight, float2(  0,  2 ) - f, d, vLen, vLob, vClip, tN );
			HdTap( vSum, vWeight, float2(  1,  2 ) - f, d, vLen, vLob, vClip, tO );

			float4 vMin = min( min( tF, tG ), min( tJ, tK ) );
			float4 vMax = max( max( tF, tG ), max( tJ, tK ) );

			// per axis: cubic weights (k) for straight lines, B-spline weights (w) for the local average
			float2 g = 1.0 - f;
			float2 k0 = -HD_SPRITE_CUBIC * f * g * g;
			float2 k3 = -HD_SPRITE_CUBIC * g * f * f;
			float2 k1 = ( ( 2.0 - HD_SPRITE_CUBIC ) * f + HD_SPRITE_CUBIC - 3.0 ) * f * f + 1.0;
			float2 k2 = 1.0 - k0 - k1 - k3;
			float2 w0 = g * g * g / 6.0;
			float2 w3 = f * f * f / 6.0;
			float2 w1 = ( 4.0 - 6.0 * f * f + 3.0 * f * f * f ) / 6.0;
			float2 w2 = 1.0 - w0 - w1 - w3;
			float4 vCubic = ( tA * k0.x + tB * k1.x + tC * k2.x + tD * k3.x ) * k0.y
				+ ( tE * k0.x + tF * k1.x + tG * k2.x + tH * k3.x ) * k1.y
				+ ( tI * k0.x + tJ * k1.x + tK * k2.x + tL * k3.x ) * k2.y
				+ ( tM * k0.x + tN * k1.x + tO * k2.x + tQ * k3.x ) * k3.y;
			float4 vMean = ( tA * w0.x + tB * w1.x + tC * w2.x + tD * w3.x ) * w0.y
				+ ( tE * w0.x + tF * w1.x + tG * w2.x + tH * w3.x ) * w1.y
				+ ( tI * w0.x + tJ * w1.x + tK * w2.x + tL * w3.x ) * w2.y
				+ ( tM * w0.x + tN * w1.x + tO * w2.x + tQ * w3.x ) * w3.y;
			float vSlant = smoothstep( 0.08, 0.3, min( abs( d.x ), abs( d.y ) ) ) * vCoherence;
			float4 c = clamp( lerp( vCubic, vSum / vWeight, vSlant ), vMin, vMax );

			// sharpen edges, not gradients or compression noise
			float4 vRange = vMax - vMin;
			float vContrast = smoothstep( 0.03, 0.12, max( max( vRange.r, vRange.g ), max( vRange.b, vRange.a ) ) );
			float4 vDelta = ( c - vMean ) * HD_SPRITE_SHARPNESS * vContrast * saturate( ( 1.0 / vRate - 1.0 ) * 4.0 );
			float4 vRoom = vDelta > 0 ? vMax - c : c - vMin;
			float4 vShare = saturate( vRoom / max( abs( vDelta ), 0.0005 ) );
			float4 vImportance = abs( vDelta ) * float4( 0.5, 1.0, 0.5, 0.7 );
			c += vDelta * ( dot( vShare, vImportance ) / max( dot( vImportance, float4( 1, 1, 1, 1 ) ), 0.000001 ) );
			c = saturate( clamp( c, vMin - 0.02, vMax + 0.02 ) );
			float3 vLow = float3( 1, 1, 1 );
			float3 vHigh = float3( 0, 0, 0 );
			HdColourRange( tF, vLow, vHigh );
			HdColourRange( tG, vLow, vHigh );
			HdColourRange( tJ, vLow, vHigh );
			HdColourRange( tK, vLow, vHigh );
			c.rgb = clamp( c.rgb, min( vLow, vHigh ) * c.a, vHigh * c.a );
			return float4( c.a > 0.002 ? c.rgb / c.a : vPlain.rgb, c.a );
	#else
			return vPlain;
	#endif
		}

	#ifdef PDX_DIRECTX_11
		// An icon made by tools/hdicons.py hides a picture of twice the size in the three low bits of its own texels (format: tools/hdhide.py).
		// Each texel stands for four small pixels. They lie on the line from the colour of the texel to that of one neighbour;
		// the low bits tell which neighbour (alpha) and, through this table, where on the line (red, green, blue).
		static const int4 HD_MARK = int4( 229, 314, 454, 89 );		// low bits of the first four texels, the sign of such an icon
		static const int2 HD_NEAR[8] = { int2( 0, -1 ), int2( 0, 1 ), int2( -1, 0 ), int2( 1, 0 ), int2( -1, -1 ), int2( 1, -1 ), int2( -1, 1 ), int2( 0, 0 ) };
		static const uint4 HD_LINES[128] = {
			uint4( 3810321180, 2793710132, 3111296057, 3164694586 ), uint4( 2644217147, 3267444798, 3762789182, 3450423615 ), uint4( 3112338751, 3378550335, 3649984832, 3447290176 ), uint4( 2812050497, 3326522177, 3124740930, 4166868803 ),
			uint4( 2959843651, 2861140036, 2776210245, 2932947782 ), uint4( 2995877446, 2743243846, 2927007302, 3076106567 ), uint4( 2693630792, 2626001224, 2547793995, 2269244491 ), uint4( 2660663372, 2324993100, 2998029645, 2829150541 ),
			uint4( 2542571597, 2991371086, 2705183310, 2543028048 ), uint4( 2223155536, 2557128016, 2943322961, 2575013970 ), uint4( 2791809362, 2608959572, 2426240853, 2776402517 ), uint4( 2442168917, 2846316886, 2441646422, 2658245462 ),
			uint4( 1844658775, 2827058520, 2091875928, 2807539800 ), uint4( 2995087961, 2575795801, 2391575641, 2593682266 ), uint4( 2123535962, 2457638746, 1936874844, 2458878812 ), uint4( 2806494812, 2847881566, 2174126430, 2494259295 ),
			uint4( 2390390367, 2442361695, 2019261791, 2374535775 ), uint4( 2407763807, 1805229407, 2690621791, 2574227552 ), uint4( 2661180001, 2341178209, 2762494050, 2324661602 ), uint4( 2507772002, 2255649381, 2858911333, 2607127141 ),
			uint4( 2575988070, 2357887846, 2273937510, 2523894118 ), uint4( 2543282280, 2340842344, 2492756328, 2224258920 ), uint4( 2424342120, 2323941992, 2356777064, 2672733032 ), uint4( 2324005737, 2240318825, 2322309481, 2378711146 ),
			uint4( 2391767402, 2238155114, 2073005162, 2506856042 ), uint4( 2722084202, 2273806187, 2307491947, 2711187564 ), uint4( 2323614828, 1453235820, 2151862380, 2611041901 ), uint4( 2273935213, 2474410093, 2625012077, 2290321261 ),
			uint4( 2639634797, 2423688046, 2390200430, 2974520942 ), uint4( 2612216687, 2425450351, 2206499951, 2173143407 ), uint4( 2389806447, 2439877231, 2436939375, 2206429808 ), uint4( 1599763824, 2424668016, 1772128112, 2289731696 ),
			uint4( 2088670576, 2523043952, 2275240561, 2408281457 ), uint4( 2256568177, 2424670065, 2623900785, 2039504242 ), uint4( 2492818546, 2509335154, 2273869170, 2239201138 ), uint4( 2323743090, 2655039602, 2157082739, 2069672563 ),
			uint4( 2089052276, 2374922356, 2206433908, 2240120180 ), uint4( 2272560756, 2322959220, 1871548532, 2627294837 ), uint4( 2324329845, 2372898421, 2290711414, 2038923894 ), uint4( 2406977142, 2189523575, 2089191287, 2289535095 ),
			uint4( 2594523512, 2292342136, 2155511928, 2206106232 ), uint4( 2572197496, 2357229689, 2240117113, 2290645369 ), uint4( 2139062137, 2172813945, 2188871033, 2340390265 ), uint4( 2239858041, 2290517369, 2256111225, 2306443641 ),
			uint4( 2472514937, 2173142138, 2459131771, 2240052091 ), uint4( 2273737851, 2391637115, 2205909627, 2222622075 ), uint4( 2188543867, 2372570235, 1887604859, 2137037691 ), uint4( 2860277116, 1466982780, 2341040508, 2206758012 ),
			uint4( 2206432124, 2223341436, 2021622652, 2206434172 ), uint4( 2256242300, 2306115964, 2238942844, 2071884925 ), uint4( 2591258237, 2189392765, 2172746877, 2223340925 ), uint4( 1989180797, 2021031549, 2389999741, 2189263485 ),
			uint4( 2222818429, 2122221437, 2290059133, 2053867645 ), uint4( 1854638461, 2410497918, 2593934462, 2138930814 ), uint4( 2155904638, 2122219390, 2155708798, 2256568702 ), uint4( 2206172030, 2256307838, 2088405630, 2374854783 ),
			uint4( 2256894335, 2189590143, 2206433151, 2273673087 ), uint4( 2189394559, 2223080575, 2222884735, 1519882111 ), uint4( 2472251519, 1434822271, 2454039167, 1430382463 ), uint4( 2695379072, 2173660288, 2105507200, 2172288896 ),
			uint4( 2139062400, 2021687680, 2189460096, 2189395072 ), uint4( 2322237824, 2036964224, 2390651265, 1988262529 ), uint4( 2239921793, 2206891649, 2206433409, 2088534401 ), uint4( 2172813697, 2189591169, 2255849089, 2104919681 ),
			uint4( 2371850881, 2373489281, 2172746114, 2088926338 ), uint4( 2189589890, 1520795010, 2139258754, 2206171522 ), uint4( 2189197954, 2172551810, 2139062914, 1971552898 ), uint4( 2122613890, 1569559426, 2009285251, 2175292035 ),
			uint4( 2475841411, 2206429827, 1922397059, 2223470979 ), uint4( 2206432387, 2222555267, 2188739203, 2105705091 ), uint4( 2172945027, 2088534915, 2139194243, 2221966467 ), uint4( 2172355715, 2222752899, 2188544643, 2004650627 ),
			uint4( 2405535363, 2505021571, 2392609156, 1973511044 ), uint4( 2156296068, 2072279428, 2105834884, 2121957764 ), uint4( 2189591172, 1970635908, 2054849668, 2105377924 ), uint4( 2138997892, 2055505028, 1751549316, 1904838276 ),
			uint4( 2239858820, 1703774596, 2638258052, 1837395333 ), uint4( 2072345733, 1786347653, 2222490757, 2004714629 ), uint4( 2071692677, 1837401477, 1938130309, 2071430789 ), uint4( 2000863877, 2256891526, 2106421126, 2223273094 ),
			uint4( 2456387206, 2155578502, 2255652230, 2038007430 ), uint4( 2105378438, 1904379526, 1787266950, 2321845126 ), uint4( 2022143879, 2072411015, 2288682631, 2071627911 ), uint4( 1871153287, 2137885319, 2387973511, 2242855816 ),
			uint4( 2241289352, 2441503112, 2290576264, 2005170824 ), uint4( 1938194056, 2255456136, 2004322440, 2237046152 ), uint4( 2307351945, 2156553865, 2122088073, 2105443977 ), uint4( 2038073481, 2321779081, 1970637193, 1887275401 ),
			uint4( 1653115529, 1652006281, 2391824522, 2324455306 ), uint4( 2106028170, 2106228618, 1804173706, 1753778314 ), uint4( 1769901962, 2168762506, 2223728267, 2072736907 ), uint4( 1972008587, 2254801547, 2338164107, 2020511115 ),
			uint4( 2205783179, 1801300107, 2443199628, 1821535372 ), uint4( 1938584204, 1837988236, 2272231052, 1586136972 ), uint4( 2104592524, 1920175244, 1586269324, 2526365837 ), uint4( 2405076109, 2387841421, 1985650829, 2303042957 ),
			uint4( 2039441806, 2273013646, 1687060622, 2137492622 ), uint4( 1987612046, 2420808078, 2292075151, 2375242127 ), uint4( 2220658831, 1535545487, 1435275407, 1084264591 ), uint4( 2123456912, 1922068624, 2456384144, 1618508176 ),
			uint4( 2539355792, 1920958096, 1519290512, 2240960401 ), uint4( 1652657297, 1819185553, 1919979921, 1986368145 ), uint4( 1306541970, 2408011922, 2490656146, 1435274130 ), uint4( 1735823762, 1837528979, 1939105172, 1821535636 ),
			uint4( 1720874388, 1368688788, 1351258772, 1484690580 ), uint4( 2528256661, 2056935573, 1553169557, 1267830421 ), uint4( 2236650645, 2086311317, 2569448341, 1620668566 ), uint4( 1352171670, 2020508310, 2304607382, 2207862167 ),
			uint4( 1801885591, 2173459864, 1754818456, 2072340632 ), uint4( 2108048537, 1569096345, 1100060057, 1684838297 ), uint4( 2185666201, 1251444122, 1317181082, 1872256155 ), uint4( 1317833371, 1874084252, 1654482332, 1901763228 ),
			uint4( 1132699549, 1402631070, 1385136542, 1217106078 ), uint4( 1400020126, 1984276638, 1654611871, 2656464287 ), uint4( 1685292959, 1765783967, 1889750432, 1583586976 ), uint4( 1283690401, 1683400097, 1556038306, 2591705507 ),
			uint4( 1503683235, 1167883683, 1467713443, 1571247780 ), uint4( 1249547685, 1167034022, 1269196456, 916293032 ), uint4( 1065457832, 1465428136, 1081320617, 1350730411 ), uint4( 1403933101, 2104388013, 1250851245, 1116114349 ),
			uint4( 1228917421, 1067414446, 1665835950, 496018350 ), uint4( 1302943919, 1330492080, 1518562993, 1231201457 ), uint4( 1235248562, 1165659570, 1083407027, 1165136821 ), uint4( 1253394871, 1032160697, 1136607930, 980327611 ),
			uint4( 1116239808, 1115064256, 597785537, 1084251075 ), uint4( 1032940996, 1078115524, 1112516806, 778413257 ), uint4( 1164150990, 1149462480, 652222937, 1017071325 ), uint4( 505405152, 1028166629, 1114205161, 1098012145 )
		};

		int4 HdBytes( in sampler2D Tex, int2 p )
		{
			return int4( Tex._Texture.Load( int3( p, 0 ) ) * 255.0 + 0.5 );
		}

		int HdLow( int4 v )
		{
			return ( v.r & 7 ) + ( v.g & 7 ) * 8 + ( v.b & 7 ) * 64;
		}

		// the five high bits, colour multiplied by alpha
		float4 HdHigh( int4 v )
		{
			float4 c = float4( v >> 3 ) / 31.0;
			return float4( c.rgb * c.a, c.a );
		}

		float HdCubic( float t )
		{
			t = abs( t );
			return t < 1.0 ? ( 1.5 * t - 2.5 ) * t * t + 1.0 : t < 2.0 ? ( ( 2.5 - 0.5 * t ) * t - 4.0 ) * t + 2.0 : 0.0;
		}

		// weights of the two small pixels of texel n along one axis; beyond the edge of the picture the outermost one is repeated
		float2 HdPair( int n, int nLo, int nHi, float vPos, float vStep )
		{
			float2 w = float2( HdCubic( ( n * 2.0 - vPos ) / vStep ), HdCubic( ( n * 2.0 + 1.0 - vPos ) / vStep ) );
			return n < nLo ? float2( w.x + w.y, 0.0 ) : n > nHi ? float2( 0.0, w.x + w.y ) : w;
		}
	#endif

		// Draws the hidden picture. False if there is none, or if the icon is reduced so much that its own texels do.
		bool HdHidden( in sampler2D Tex, float2 vUV, float2 vLocal, bool bSkip, out float4 vIcon )
		{
			bool bFound = false;
			vIcon = float4( 0, 0, 0, 0 );
	#ifdef PDX_DIRECTX_11
			float2 vStep = abs( ddx( vUV ) ) + abs( ddy( vUV ) );
			float2 vFrame = vStep / max( abs( ddx( vLocal ) ) + abs( ddy( vLocal ) ), 0.0000001 );
			float2 vSize;
			Tex._Texture.GetDimensions( vSize.x, vSize.y );
			vStep = max( vStep * vSize * 2.0, 1.0 );		// small pixels per pixel on the screen
			if ( !bSkip && max( vStep.x, vStep.y ) < 5.0 && HdLow( HdBytes( Tex, int2( 0, 0 ) ) ) == HD_MARK.x && HdLow( HdBytes( Tex, int2( 1, 0 ) ) ) == HD_MARK.y
				&& HdLow( HdBytes( Tex, int2( 2, 0 ) ) ) == HD_MARK.z && HdLow( HdBytes( Tex, int2( 3, 0 ) ) ) == HD_MARK.w )
			{
				int2 vLo;
				int2 vHi;
				HdBounds( vSize, vUV, vLocal, vFrame, vLo, vHi );

				// Catmull-Rom, widened when the picture is reduced
				float2 vPos = vUV * vSize * 2.0 - 0.5;
				int2 vFirst = int2( ceil( vPos - 2.0 * vStep ) ) >> 1;
				int2 vLast = int2( floor( vPos + 2.0 * vStep ) ) >> 1;
				float4 vSum = float4( 0, 0, 0, 0 );
				float vWeight = 0;
				[loop] for ( int y = vFirst.y; y <= vLast.y; ++y )
				{
					float2 vRows = HdPair( y, vLo.y, vHi.y, vPos.y, vStep.y );
					[loop] for ( int x = vFirst.x; x <= vLast.x; ++x )
					{
						float2 vCols = HdPair( x, vLo.x, vHi.x, vPos.x, vStep.x );
						float4 w = float4( vRows.x * vCols, vRows.y * vCols );
						int2 p = clamp( int2( x, y ), vLo, vHi );
						int4 v = HdBytes( Tex, p );
						int nWay = v.a & 7;
						float4 c = HdHigh( v );
						float4 s = float4( 0, 0, 0, 0 );
						float4 d = float4( 0, 0, 0, 0 );
						if ( nWay == 7 || v.a < 8 )		// four alike, all eight bits are colour; or nothing here at all
							c.rgb = float3( v.rgb ) / 255.0 * c.a;
						else
						{
							int i = HdLow( v );
							uint n = HD_LINES[i >> 2][i & 3];
							s = float4( uint4( n, n >> 8, n >> 16, n >> 24 ) & 255 ) / 64.0 - 2.0;
							d = c - HdHigh( HdBytes( Tex, p + HD_NEAR[nWay] ) );
						}
						vSum += saturate( c + s.x * d ) * w.x + saturate( c + s.y * d ) * w.y + saturate( c + s.z * d ) * w.z + saturate( c + s.w * d ) * w.w;
						vWeight += dot( w, float4( 1, 1, 1, 1 ) );
					}
				}
				vSum = saturate( vSum / vWeight );
				vSum.a = max( vSum.a, max( vSum.r, max( vSum.g, vSum.b ) ) );
				vIcon = vSum.a > 0.004 ? float4( vSum.rgb / vSum.a, vSum.a ) : float4( 0, 0, 0, 0 );
				bFound = true;
			}
	#endif
			return bFound;
		}

		float4 HdSprite( in sampler2D Tex, float2 vUV, float2 vLocal )
		{
			float4 vBig;
			bool bBig = HdHidden( Tex, vUV, vLocal, false, vBig );
			float4 vSprite = HdSpriteUnless( Tex, vUV, vLocal, bBig );
			return bBig ? vBig : vSprite;
		}
	#endif	// HD_SPRITE_CORE

		// The emblem of a flag comes from a texture without mipmaps that is often larger than it is drawn: reduce it properly.
		float4 HdEmblem( in sampler2D Tex, float2 vUV )
		{
			float4 vColor = HdSprite( Tex, vUV, vUV );
	#ifdef PDX_DIRECTX_11
			float2 vSize;
			Tex._Texture.GetDimensions( vSize.x, vSize.y );
			float2 vStep = ( abs( ddx( vUV ) ) + abs( ddy( vUV ) ) ) * vSize;		// texels per pixel
			float vMost = max( vStep.x, vStep.y );
			if ( vMost > 1.02 && vMost < 8.0 && min( vUV.x, vUV.y ) >= 0.0 && max( vUV.x, vUV.y ) <= 1.0 )
			{
				vStep = max( vStep, 1.0 );
				float2 vPos = vUV * vSize - 0.5;
				int2 vFirst = int2( ceil( vPos - 2.0 * vStep ) );
				int2 vLast = int2( floor( vPos + 2.0 * vStep ) );
				int2 vHi = int2( vSize ) - 1;
				float4 vSum = float4( 0, 0, 0, 0 );
				float vWeight = 0;
				[loop] for ( int y = vFirst.y; y <= vLast.y; ++y )
				{
					float vRow = HdCubic( ( float( y ) - vPos.y ) / vStep.y );
					[loop] for ( int x = vFirst.x; x <= vLast.x; ++x )
					{
						float w = vRow * HdCubic( ( float( x ) - vPos.x ) / vStep.x );
						vSum += HdTexel( Tex, int2( x, y ), int2( 0, 0 ), vHi ) * w;
						vWeight += w;
					}
				}
				vSum /= vWeight;
				vColor = vSum.a > 0.002 ? float4( saturate( vSum.rgb / vSum.a ), saturate( vSum.a ) ) : float4( 0, 0, 0, 0 );
			}
	#endif
			return vColor;
		}

		// One layer of the landscape and city of a colony, or of the room behind a portrait (made by tools/hdscene.py).
		// Up to eleven lie on top of each other and most of each is transparent: nothing to compute there.
		float4 HdLayer( in sampler2D Tex, float2 vUV )
		{
			float4 vColor = tex2D( Tex, vUV );
	#ifdef PDX_DIRECTX_11
			float2 vSize;
			Tex._Texture.GetDimensions( vSize.x, vSize.y );
			float2 d = 1.5 * max( 1.0 / vSize, abs( ddx( vUV ) ) + abs( ddy( vUV ) ) );
			float vNear = tex2D( Tex, vUV - d ).a + tex2D( Tex, vUV + d ).a + tex2D( Tex, vUV + float2( d.x, -d.y ) ).a + tex2D( Tex, vUV + float2( -d.x, d.y ) ).a;
			bool bNone = vColor.a + vNear <= 0.0;
			float4 vBig;
			bool bBig = HdHidden( Tex, vUV, vUV, bNone, vBig );
			vColor = HdSpriteUnless( Tex, vUV, vUV, bNone || bBig );
			vColor = bBig ? vBig : vColor;
	#endif
			return vColor;
		}
	]]
}
